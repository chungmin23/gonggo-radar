"""섹션 평가: 공식 기준·루브릭 (FR-PLN-05~07, TRD 4-6 evaluate).

- LLM_EVAL, temperature 0, 본문과 기준만 입력 (생성 맥락 없음).
  temperature를 거절하는 모델이면 llm/client.py가 빼고 다시 요청한다. 재현성은 평가 캐시가 지킨다.
- 인용(quote)이 본문에 없거나 등급이 0~5 밖이면 그 항목은 무효 → 1회 재평가.
  재평가 후에도 무효인 항목이 있으면 '평가 실패'로 점수를 만들지 않는다.
- 점수는 scoring.py가 등급으로 환산한다.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Protocol

from llm.client import CallContext
from plans.facts import to_needs_info
from plans.prompts import PROMPT_VERSION, evaluate_messages
from plans.rubric import RUBRIC_POINTS
from plans.scoring import MAX_GRADE, score_section
from schemas.analysis_v1 import OfficialCriterionRef, TemplateSection
from schemas.plans import (
    EvaluateOut,
    OfficialGrade,
    RubricGrade,
    SectionEvaluation,
    SectionScores,
)

EVAL_TEMPERATURE = 0


class StructuredLLM(Protocol):
    async def chat_structured(self, **kwargs: Any) -> Any: ...


def scored_criteria(section: TemplateSection) -> list[OfficialCriterionRef]:
    """배점이 있는 공식 기준만 평가한다. 없으면 '공식 배점 없음'."""
    return [c for c in section.official_criteria if c.points is not None]


def eval_cache_key(section: TemplateSection, text: str, model: str) -> str:
    """같은 본문·기준·모델·프롬프트면 같은 키 (NFR-PLN-04, TC-PLN-08)."""
    payload = {
        "text": text,
        "title": section.title,
        "guidance": section.guidance,
        "criteria": [c.model_dump() for c in scored_criteria(section)],
        "model": model,
        "prompt_version": PROMPT_VERSION,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _quote_ok(quote: str, text: str) -> bool:
    q = _squash(quote)
    return bool(q) and q in _squash(text)


def _valid_grade(grade: int) -> bool:
    return 0 <= grade <= MAX_GRADE


def _collect(
    out: EvaluateOut, text: str, criteria: list[OfficialCriterionRef]
) -> tuple[dict[str, RubricGrade], dict[str, OfficialGrade]]:
    """유효한 항목만 고른다 (같은 항목이 여럿이면 처음 유효한 것)."""
    rubric: dict[str, RubricGrade] = {}
    for g in out.rubric:
        if g.item not in rubric and _valid_grade(g.grade) and _quote_ok(g.quote, text):
            rubric[g.item] = RubricGrade(
                item=g.item, grade=g.grade, quote=g.quote, reason=g.reason, suggestion=g.suggestion
            )
    ids = {c.id for c in criteria}
    official: dict[str, OfficialGrade] = {}
    for g in out.official:
        if (
            g.criterion_id in ids
            and g.criterion_id not in official
            and _valid_grade(g.grade)
            and _quote_ok(g.quote, text)
        ):
            official[g.criterion_id] = OfficialGrade(
                criterion_id=g.criterion_id, grade=g.grade, quote=g.quote, reason=g.reason
            )
    return rubric, official


def _missing(
    rubric: dict[str, RubricGrade],
    official: dict[str, OfficialGrade],
    criteria: list[OfficialCriterionRef],
) -> list[str]:
    return [i for i in RUBRIC_POINTS if i not in rubric] + [
        c.id for c in criteria if c.id not in official
    ]


async def evaluate_section(
    llm: StructuredLLM,
    model: str,
    section: TemplateSection,
    text: str,
    ctx: CallContext | None = None,
) -> tuple[SectionEvaluation, SectionScores | None]:
    criteria = scored_criteria(section)

    async def call() -> EvaluateOut:
        return await llm.chat_structured(
            purpose="plan_evaluate",
            model=model,
            messages=evaluate_messages(section, text, criteria),
            response_model=EvaluateOut,
            ctx=ctx,
            temperature=EVAL_TEMPERATURE,
        )

    first = await call()
    rubric, official = _collect(first, text, criteria)
    needs = first.needs_info
    if _missing(rubric, official, criteria):
        retry = await call()
        r2, o2 = _collect(retry, text, criteria)
        rubric = {**r2, **rubric}  # 처음에 유효했던 항목은 그대로 둔다
        official = {**o2, **official}
        needs = [*needs, *retry.needs_info]
    invalid = _missing(rubric, official, criteria)

    rubric_list = [rubric[i] for i in RUBRIC_POINTS if i in rubric]
    official_list = [official[c.id] for c in criteria if c.id in official]
    scores: SectionScores | None = None
    if not invalid:
        scores, official_list = score_section(rubric_list, official_list, criteria)

    evaluation = SectionEvaluation(
        official=official_list,
        rubric=rubric_list,
        needs_info=to_needs_info(section.key, needs),
        invalid=invalid,
    )
    return evaluation, scores
