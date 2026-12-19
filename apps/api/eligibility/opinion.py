"""④ 정성 조건 LLM 의견 + 캐시 (FR-ELG-07·13, NFR-ELG-01·02·04, TC-ELG-08·09).

- 상태는 계속 판단 불가(qualitative). 의견은 표시용으로만 붙는다
- eligibility_opinions (company_id, announcement_id, rule_id)에 캐시:
  company_updated_at·analyzed_hash가 지금과 같으면 재사용, 다르면 다시 만든다
- 요청당 새 의견은 최대 5개. 실패하면 의견 없이 warnings: opinion_failed
- 샘플 기업의 의견은 모든 사용자가 같이 쓴다 (company_id가 같으므로)
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from eligibility.prompts import PROMPT_VERSION, SYSTEM
from llm.client import CallContext
from schemas.analysis_v1 import AnnouncementAnalysisRow, Rule, RuleGroup
from schemas.eligibility import Condition, EligibilityResponse, Opinion, OpinionOut

logger = logging.getLogger(__name__)

MAX_NEW_OPINIONS = 5
_COMPANY_FIELDS = (
    "name",
    "is_pre_founder",
    "founded_at",
    "business_status",
    "region",
    "annual_revenue",
    "employee_count",
    "industry_ksic",
    "industry_text",
    "extra_fields",
)
_PLAN_INFO_CHARS = 1200


def _rules_by_id(analysis: AnnouncementAnalysisRow) -> dict[str, Rule]:
    out: dict[str, Rule] = {}
    root = analysis.eligibility_rules.root
    for item in root.items if root else []:
        for r in item.rules if isinstance(item, RuleGroup) else [item]:
            out[r.id] = r
    return out


def _same_time(a: Any, b: Any) -> bool:
    """timestamptz 문자열 비교 (표기가 달라도 같은 시각이면 같음)."""
    if a is None or b is None:
        return False
    try:
        return datetime.fromisoformat(str(a)) == datetime.fromisoformat(str(b))
    except ValueError:
        return str(a) == str(b)


def company_context(company: dict[str, Any]) -> str:
    info = {k: company.get(k) for k in _COMPANY_FIELDS if company.get(k) not in (None, "", {}, [])}
    plan = json.dumps(company.get("plan_info") or {}, ensure_ascii=False)[:_PLAN_INFO_CHARS]
    return json.dumps(info, ensure_ascii=False, default=str) + f"\nplan_info: {plan}"


def messages(rule: Rule, company: dict[str, Any]) -> list[dict[str, str]]:
    quotes = " / ".join(e.quote for e in rule.evidence[:3])
    condition = f"kind={rule.kind}\n조건: {rule.text}\n공고 원문: {quotes}"
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": (
                f"<condition>\n{condition}\n</condition>\n"
                f"<company>\n{company_context(company)}\n</company>"
            ),
        },
    ]


async def attach_opinions(
    result: EligibilityResponse,
    analysis: AnnouncementAnalysisRow,
    company: dict[str, Any],
    repo: Any,
    user: Any,
    *,
    llm: Any = None,
    model: str | None = None,
) -> EligibilityResponse:
    targets = [c for c in result.conditions if c.reason == "qualitative"]
    if not targets or result.company_id is None:
        return result
    if llm is None or model is None:
        from llm.client import get_llm
        from shared.settings import get_settings

        llm, model = llm or get_llm(), model or get_settings().LLM_SMALL

    cached = await asyncio.to_thread(repo.opinions, result.company_id, analysis.announcement_id)
    rules = _rules_by_id(analysis)
    fresh: list[Condition] = []
    for c in targets:
        row = cached.get(c.rule_id)
        if (
            row
            and row.get("analyzed_hash") == analysis.analyzed_hash
            and _same_time(row.get("company_updated_at"), company.get("updated_at"))
        ):
            c.opinion = Opinion(leaning=row["opinion"]["leaning"], reason=row["opinion"]["reason"])
        else:
            fresh.append(c)

    todo, later = fresh[:MAX_NEW_OPINIONS], fresh[MAX_NEW_OPINIONS:]
    ctx = CallContext(
        prompt_version=PROMPT_VERSION,
        announcement_id=analysis.announcement_id,
        user_id=getattr(user, "id", None),
    )

    async def make(c: Condition) -> bool:
        rule = rules.get(c.rule_id)
        if rule is None:
            return False
        try:
            out: OpinionOut = await llm.chat_structured(
                purpose="eligibility_opinion",
                model=model,
                messages=messages(rule, company),
                response_model=OpinionOut,
                ctx=ctx,
            )
        except Exception as e:  # 의견 실패는 판정을 막지 않는다 (TRD 9장)
            logger.warning("정성 의견 실패 rule=%s: %s", c.rule_id, e)
            return False
        c.opinion = Opinion(leaning=out.leaning, reason=out.reason)
        try:
            await asyncio.to_thread(repo.save_opinion, _row(c, rule, out))
        except Exception:  # 캐시 저장 실패: 이번 응답엔 의견을 그대로 보여 준다
            logger.exception("정성 의견 저장 실패 rule=%s", c.rule_id)
        return True

    def _row(c: Condition, rule: Rule, out: OpinionOut) -> dict[str, Any]:
        return dict(
            company_id=result.company_id,
            announcement_id=analysis.announcement_id,
            rule_id=c.rule_id,
            company_updated_at=company.get("updated_at"),
            analyzed_hash=analysis.analyzed_hash,
            opinion={
                **out.model_dump(),
                "quote": rule.evidence[0].quote if rule.evidence else None,
            },
            model=model,
            prompt_version=PROMPT_VERSION,
        )

    ok = await asyncio.gather(*(make(c) for c in todo))
    if not all(ok):
        result.warnings.append("opinion_failed")
    if later:
        result.warnings.append("opinion_partial")
    return result
