"""양식 결정과 기본 양식 (FR-PLN-01·02·13, TRD 4-6 준비 2~5단계).

결정 순서: 지정 → 지침 → 분야별 기본 → 차단. 분석이 정한 template_source를 따르고,
기본 양식이면 공고 요구와 다를 수 있다고 표시한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from plans.templates.psst import PSST
from schemas.analysis_v1 import (
    AnnouncementAnalysisRow,
    BlockedReason,
    RequiredInput,
    TemplateSection,
)
from schemas.plans import MissingInput

# P1에서 rnd·export·sales·general 추가 (FR-PLN-14)
DEFAULT_TEMPLATES: dict[str, list[TemplateSection]] = {"psst": PSST}
FALLBACK_TEMPLATE = "psst"


@dataclass(frozen=True)
class ResolvedTemplate:
    source: str  # designated / guideline / default / blocked
    ref: str | None
    variant: str | None
    sections: list[TemplateSection] = field(default_factory=list)
    default_notice: bool = False
    blocked_reason: BlockedReason | None = None


def resolve_template(
    analysis: AnnouncementAnalysisRow, variant_name: str | None
) -> ResolvedTemplate:
    """variant_name은 자격 판정의 template_variant.name. 없거나 맞는 것이 없으면 첫 variant."""
    source = analysis.template_source
    if source == "blocked":
        return ResolvedTemplate(
            source, analysis.template_ref, None, blocked_reason=analysis.blocked_reason
        )
    if source == "default":
        ref = (
            analysis.template_ref
            if analysis.template_ref in DEFAULT_TEMPLATES
            else FALLBACK_TEMPLATE
        )
        return ResolvedTemplate(
            source, ref, None, list(DEFAULT_TEMPLATES[ref]), default_notice=True
        )

    variants = analysis.template_sections.variants
    chosen = next(
        (v for v in variants if v.name == variant_name), variants[0] if variants else None
    )
    if chosen is None:  # 지정·지침인데 섹션이 없으면 분석 오류. 생성하지 않는다
        return ResolvedTemplate(
            "blocked", analysis.template_ref, None, blocked_reason="parse_failed"
        )
    common = analysis.template_sections.required_inputs
    sections = [
        s.model_copy(update={"required_inputs": [*common, *s.required_inputs]})
        if i == 0 and common
        else s
        for i, s in enumerate(chosen.sections)
    ]
    return ResolvedTemplate(source, analysis.template_ref, chosen.name, sections)


def missing_inputs(
    sections: list[TemplateSection], plan_info: Mapping[str, Any], inputs: Mapping[str, Any]
) -> list[MissingInput]:
    """양식이 요구한 칸 중 비어 있는 것만 (FR-PLN-02). 같은 키는 처음 나온 섹션에 한 번만."""
    seen: set[str] = set()
    missing: list[MissingInput] = []
    for s in sections:
        for r in required_inputs(s):
            if r.key in seen:
                continue
            seen.add(r.key)
            scope = "profile" if r.scope == "profile" else "plan"
            value = (plan_info if scope == "profile" else inputs).get(r.key)
            if value in (None, "", [], {}):
                missing.append(MissingInput(key=r.key, label=r.label, section=s.key, scope=scope))
    return missing


def required_inputs(section: TemplateSection) -> list[RequiredInput]:
    """사업비 섹션은 총액 키를 따로 적지 않았어도 요구한다 (budget_sum 검사에 필요)."""
    reqs = list(section.required_inputs)
    if section.budget and all(r.key != section.budget.total_key for r in reqs):
        reqs.append(RequiredInput(key=section.budget.total_key, label="총 사업비", scope="profile"))
    return reqs
