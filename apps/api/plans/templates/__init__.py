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
    BudgetRule,
    RequiredInput,
    TemplateSection,
)
from schemas.plans import MissingInput, SectionDraft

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


# ---- 목차 직접 입력·편집 (FR-PLN-27) ----

# 사용자가 새로 만든 섹션에 묻는 기본 질문 세트 (이미 기업 정보에 있으면 묻지 않음)
CUSTOM_BASE_INPUTS = [
    RequiredInput(key="item_name", label="창업 아이템명", scope="profile"),
    RequiredInput(key="item_summary", label="아이템 한 줄 소개", scope="profile"),
    RequiredInput(key="target_customer", label="목표 고객", scope="profile"),
    RequiredInput(key="problem", label="고객이 겪는 문제", scope="profile"),
    RequiredInput(key="solution", label="해결 방법과 핵심 기능", scope="profile"),
    RequiredInput(key="founder_career", label="대표자 주요 경력", scope="profile"),
]
CUSTOM_BASE_KEYS = [r.key for r in CUSTOM_BASE_INPUTS]
BUDGET_ITEMS_INPUT = RequiredInput(key="budget", label="사업비 항목별 금액", scope="profile")
CUSTOM_KEY_PREFIX = "u"


def build_sections(
    original: list[TemplateSection], drafts: list[SectionDraft], blind: bool
) -> tuple[list[TemplateSection], bool]:
    """입력한 목차 → 섹션 정의와 '공고 목차를 고쳤는지'.

    key가 원래 섹션과 같으면 그 섹션의 필요한 입력·평가 항목·근거를 유지하고,
    새 섹션(u1, u2 …)에는 기본 질문 세트를 붙인다. 블라인드는 계획서 전체에 한 값.
    """
    by_key = {s.key: s for s in original}
    used: set[str] = set()
    sections: list[TemplateSection] = []
    n = 0
    for d in drafts:
        base = by_key.get(d.key) if d.key and d.key not in used else None
        if base is not None:
            key = base.key
        else:
            n += 1
            while f"{CUSTOM_KEY_PREFIX}{n}" in by_key:
                n += 1
            key = f"{CUSTOM_KEY_PREFIX}{n}"
        used.add(key)
        reqs = list(base.required_inputs) if base else list(CUSTOM_BASE_INPUTS)
        budget = None
        if d.budget:
            budget = base.budget if base and base.budget else BudgetRule(total_key="budget_total")
            if all(r.key != BUDGET_ITEMS_INPUT.key for r in reqs):
                reqs.append(BUDGET_ITEMS_INPUT)
        sections.append(
            TemplateSection(
                key=key,
                title=d.title.strip(),
                guidance=(d.guidance or "").strip() or None,
                max_chars=d.max_chars,
                blind=blind,
                budget=budget,
                required_inputs=reqs,
                official_criteria=list(base.official_criteria) if base else [],
                evidence=list(base.evidence) if base else [],
            )
        )
    return sections, _shape(sections) != _shape(original)


def _shape(sections: list[TemplateSection]) -> list[tuple[Any, ...]]:
    """'고쳤는지' 비교에 쓰는 값 (화면에서 바꿀 수 있는 칸만)."""
    return [
        (s.key, s.title, s.guidance, s.max_chars, s.blind, s.budget is not None) for s in sections
    ]


def required_inputs(section: TemplateSection) -> list[RequiredInput]:
    """사업비 섹션은 총액 키를 따로 적지 않았어도 요구한다 (budget_sum 검사에 필요)."""
    reqs = list(section.required_inputs)
    if section.budget and all(r.key != section.budget.total_key for r in reqs):
        reqs.append(RequiredInput(key=section.budget.total_key, label="총 사업비", scope="profile"))
    return reqs
