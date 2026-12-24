"""⑤ 집계: 공고 결과, 추가 질문, 우대 해당 여부, 양식 variant (FR-ELG-04·06·08·15).

- 공고 결과 = 가장 나쁜 조건 (극복 불가 > 판단 불가 > 보완 가능 > 충족)
- OR 묶음 = 가장 좋은 조건, AND = 가장 나쁜 조건
"""

from __future__ import annotations

from typing import Any

from eligibility.compare import support_history
from schemas.analysis_v1 import PreferenceItem, TemplateVariant
from schemas.eligibility import EligibilityStatus, PreferenceResult, TemplateVariantRef

# 나쁜 정도 (클수록 나쁨)
SEVERITY: dict[str, int] = {"met": 0, "remediable": 1, "unknown": 2, "unmet": 3}


def worst(statuses: list[EligibilityStatus]) -> EligibilityStatus:
    return max(statuses, key=lambda s: SEVERITY[s]) if statuses else "met"


def best(statuses: list[EligibilityStatus]) -> EligibilityStatus:
    return min(statuses, key=lambda s: SEVERITY[s]) if statuses else "met"


_CERT_WORDS = {
    "venture": ("벤처",),
    "innobiz": ("이노비즈",),
    "mainbiz": ("메인비즈",),
    "women": ("여성기업",),
    "social": ("사회적기업",),
}


def preference_applies(pref: PreferenceItem, company: dict[str, Any]) -> bool | None:
    """우대 해당 여부 (자격에는 영향 없음). 판단할 근거가 없으면 None."""
    extra = company.get("extra_fields") or {}
    key = pref.custom_key
    if key is None:
        if pref.field == "is_pre_founder" and company.get("is_pre_founder") is not None:
            return bool(company["is_pre_founder"])
        return None
    value = extra.get(key)
    if value is None:
        return None
    if key == "founder_gender":
        return value == "female" if "여성" in pref.text else None
    if key == "certifications":
        wanted = [c for c, words in _CERT_WORDS.items() if any(w in pref.text for w in words)]
        return bool(set(wanted) & set(value)) if wanted else None
    if key == "ip_count":
        return isinstance(value, int | float) and value > 0
    if key == "prior_support":
        history = support_history(value)
        return None if history is None else bool(history)
    if isinstance(value, bool):
        return value
    return None


def preferences(items: list[PreferenceItem], company: dict[str, Any]) -> list[PreferenceResult]:
    return [PreferenceResult(text=p.text, applies=preference_applies(p, company)) for p in items]


_PRE = {"pre_founder", "예비창업자"}
_COMPANY = {"company", "early_stage", "기업", "기창업자", "초기창업자"}


def template_variant(
    variants: list[TemplateVariant], company: dict[str, Any]
) -> TemplateVariantRef | None:
    """기업 상태에 맞는 양식 (TC-ELG-11). 하나뿐이면 그것, 맞는 게 없으면 공통(all) → null."""
    if not variants:
        return None
    if len(variants) == 1:
        v = variants[0]
        return TemplateVariantRef(name=v.name, applies_when=v.applies_when)
    pre = company.get("is_pre_founder")
    wanted = _PRE if pre is True else _COMPANY if pre is False else set()
    for v in variants:
        tags = {(v.applies_when or "").strip(), v.name}
        if any(t in wanted or any(w in t for w in wanted) for t in tags if t):
            return TemplateVariantRef(name=v.name, applies_when=v.applies_when)
    for v in variants:
        if (v.applies_when or "all") == "all":
            return TemplateVariantRef(name=v.name, applies_when=v.applies_when)
    return None
