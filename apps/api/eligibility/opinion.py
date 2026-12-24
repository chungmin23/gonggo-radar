"""④ 정성 조건 LLM 의견 + 캐시 (FR-ELG-07·13, NFR-ELG-01·02·04, TC-ELG-08·09).

- 상태는 계속 판단 불가(qualitative). 의견은 표시용으로만 붙는다
- eligibility_opinions (company_id, announcement_id, rule_id)에 캐시:
  company_updated_at·analyzed_hash가 지금과 같고 조건 내용(opinion.rule_key)도 같으면 재사용,
  다르면 다시 만든다. 공고가 그대로여도 다시 분석하면 같은 rule_id가 다른 조건일 수 있다
- 요청 안에서 새 의견은 최대 5개(응답을 빨리 주려고). 나머지는 응답 뒤 백그라운드로 채우고
  warnings: opinion_partial (웹이 잠시 뒤 다시 불러 캐시로 보여 줌, E2E 12/20 N4)
- 실패하면 의견 없이 warnings: opinion_failed
- 샘플 기업의 의견은 모든 사용자가 같이 쓴다 (company_id가 같으므로)
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime
from typing import Any

from eligibility.prompts import PROMPT_VERSION, SYSTEM
from llm.client import CallContext
from schemas.analysis_v1 import AnnouncementAnalysisRow, Rule, RuleGroup
from schemas.eligibility import Condition, EligibilityResponse, Opinion, OpinionOut

logger = logging.getLogger(__name__)

MAX_NEW_OPINIONS = 5  # 요청 안에서 기다리는 새 의견 수
MAX_BACKFILL = 40  # 응답 뒤 한 번에 채우는 최대 수 (공고 1건의 정성 조건은 보통 이보다 적음)
BACKFILL_CONCURRENCY = 5
# 백그라운드로 만드는 중인 의견: (company_id, announcement_id) → rule_id들.
# 같은 의견을 두 번 만들지 않게 요청 안에서는 이 rule은 건너뛴다
_IN_FLIGHT: dict[tuple[int, int], set[str]] = {}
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


def rule_key(rule: Rule) -> str:
    """조건 내용의 지문: LLM에 보내는 종류·문구·원문이 같으면 같다."""
    content = [rule.kind, rule.text, [e.quote for e in rule.evidence[:3]]]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()[:16]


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
    background: Any = None,  # fastapi.BackgroundTasks. 없으면 남은 의견은 다음 요청에서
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
        rule = rules.get(c.rule_id)
        if (
            row
            and rule is not None
            and row["opinion"].get("rule_key") == rule_key(rule)
            and row.get("analyzed_hash") == analysis.analyzed_hash
            and _same_time(row.get("company_updated_at"), company.get("updated_at"))
        ):
            c.opinion = Opinion(leaning=row["opinion"]["leaning"], reason=row["opinion"]["reason"])
        else:
            fresh.append(c)

    key = (result.company_id, analysis.announcement_id)
    busy = _IN_FLIGHT.get(key, set())
    waiting = [c for c in fresh if c.rule_id in busy]  # 백그라운드가 만드는 중
    fresh = [c for c in fresh if c.rule_id not in busy]
    todo, later = fresh[:MAX_NEW_OPINIONS], fresh[MAX_NEW_OPINIONS:]
    ctx = CallContext(
        prompt_version=PROMPT_VERSION,
        announcement_id=analysis.announcement_id,
        user_id=getattr(user, "id", None),
    )

    gen = _Generator(llm, model, ctx, repo, rules, company, analysis, result.company_id)

    async def make(c: Condition) -> bool:
        out = await gen.one(c.rule_id)
        if out is None:
            return False
        c.opinion = Opinion(leaning=out.leaning, reason=out.reason)
        return True

    ok = await asyncio.gather(*(make(c) for c in todo))
    if not all(ok):
        result.warnings.append("opinion_failed")
    if later and background is not None:
        ids = [c.rule_id for c in later[:MAX_BACKFILL]]
        _IN_FLIGHT.setdefault(key, set()).update(ids)
        background.add_task(backfill, gen, key, ids)
    if later or waiting:
        result.warnings.append("opinion_partial")
    return result


class _Generator:
    """의견 1개 만들기 + 캐시 저장. 요청 안과 백그라운드가 같이 쓴다."""

    def __init__(self, llm, model, ctx, repo, rules, company, analysis, company_id):  # noqa: ANN001
        self.llm, self.model, self.ctx, self.repo = llm, model, ctx, repo
        self.rules, self.company, self.analysis, self.company_id = (
            rules,
            company,
            analysis,
            company_id,
        )

    async def one(self, rule_id: str) -> OpinionOut | None:
        rule = self.rules.get(rule_id)
        if rule is None:
            return None
        try:
            out: OpinionOut = await self.llm.chat_structured(
                purpose="eligibility_opinion",
                model=self.model,
                messages=messages(rule, self.company),
                response_model=OpinionOut,
                ctx=self.ctx,
            )
        except Exception as e:  # 의견 실패는 판정을 막지 않는다 (TRD 9장)
            logger.warning("정성 의견 실패 rule=%s: %s", rule_id, e)
            return None
        try:
            await asyncio.to_thread(self.repo.save_opinion, self._row(rule, out))
        except Exception:  # 캐시 저장 실패: 이번 응답엔 의견을 그대로 보여 준다
            logger.exception("정성 의견 저장 실패 rule=%s", rule_id)
        return out

    def _row(self, rule: Rule, out: OpinionOut) -> dict[str, Any]:
        return dict(
            company_id=self.company_id,
            announcement_id=self.analysis.announcement_id,
            rule_id=rule.id,
            company_updated_at=self.company.get("updated_at"),
            analyzed_hash=self.analysis.analyzed_hash,
            opinion={
                **out.model_dump(),
                "quote": rule.evidence[0].quote if rule.evidence else None,
                "rule_key": rule_key(rule),
            },
            model=self.model,
            prompt_version=PROMPT_VERSION,
        )


async def backfill(gen: _Generator, key: tuple[int, int], rule_ids: list[str]) -> None:
    """응답 뒤 남은 의견을 채운다. 실패한 것은 다음 판정 요청에서 다시 시도된다."""
    sem = asyncio.Semaphore(BACKFILL_CONCURRENCY)

    async def run(rid: str) -> None:
        async with sem:
            try:
                await gen.one(rid)
            finally:
                _IN_FLIGHT.get(key, set()).discard(rid)

    try:
        await asyncio.gather(*(run(r) for r in rule_ids))
    finally:
        if not _IN_FLIGHT.get(key):
            _IN_FLIGHT.pop(key, None)
