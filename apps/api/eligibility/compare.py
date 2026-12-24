"""② 조건 비교: 연산자 7종 (FR-ELG-02·10·12, TRD 4-5).

기업 값이 없으면 None(모름)을 돌려준다. 모르는 값을 "아니오"로 보지 않는다 (NFR-ELG-03).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from eligibility.derive import company_age, founder_age
from schemas.analysis_v1 import Rule
from shared.ksic import NATIONWIDE, split_area

NOT_STARTED = "not_started"  # 예비창업자의 영업 상태 (저장값 아님, 비교에만)
_COLUMN_FIELDS = {
    "company_size": "company_size",
    "annual_revenue": "annual_revenue",
    "employee_count": "employee_count",
    "industry": "industry_ksic",
    "business_status": "business_status",
    "is_pre_founder": "is_pre_founder",
}


# 지역 조건: 값은 "시도" 또는 "시도 시군구". 기업 값은 (시도 컬럼, 시군구 컬럼)
AREA_FIELDS = {
    "region": ("region", "region_sigungu"),
    "founder_region": ("founder_region", "founder_sigungu"),
}


_NO_HISTORY_RE = re.compile(
    r"(?:해당\s*)?(?:없음|없습니다|없어요|없다|사항\s*없음)|아니[요오]|무|-|no|none", re.IGNORECASE
)


def support_history(value: Any) -> list[str] | None:
    """이전에 받은 지원사업 이름 목록. 모르면 None, "없음"이면 빈 목록.

    목록(DATA_MODEL 6-8)이 원칙이지만 판정 화면의 답은 글자로 저장된다.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return ["있음"] if value else []
    parts = value if isinstance(value, list) else re.split(r"[,\n]", str(value))
    names = [str(p).strip() for p in parts if str(p).strip()]
    if not names and not isinstance(value, list):
        return None  # 빈 칸은 답이 아니다
    return [n for n in names if not _NO_HISTORY_RE.fullmatch(n.rstrip("."))]


def company_value(rule: Rule, company: dict[str, Any], on: date) -> Any:
    """조건 필드에 해당하는 기업 값. 모르면 None. 지역은 '시도' 또는 '시도 시군구' 글자."""
    f = rule.field
    if f in AREA_FIELDS:
        sido_col, sgg_col = AREA_FIELDS[f]
        sido, sgg = company.get(sido_col), company.get(sgg_col)
        if not sido:
            return None
        return f"{sido} {sgg}" if sgg else sido
    if f == "business_age_years":
        return company_age(company, on)
    if f == "founder_age":
        return founder_age(company, on)
    if f == "business_status" and company.get("business_status") is None:
        # 예비창업자는 개업 전: 휴·폐업 제외 조건엔 해당하지 않고, 영업 중 조건은 만족하지 않는다
        return NOT_STARTED if company.get("is_pre_founder") is True else None
    if f in _COLUMN_FIELDS:
        return company.get(_COLUMN_FIELDS[f])
    if f == "custom" and rule.custom_key:
        extra = company.get("extra_fields") or {}
        value = extra.get(rule.custom_key)
        return support_history(value) if rule.custom_key == "prior_support" else value
    return None


def rule_applies(rule: Rule, actual: Any) -> bool | None:
    """조건이 말하는 상태에 기업 값(또는 보완 계획 값)이 해당하는가. 모르면 None."""
    if rule.field in AREA_FIELDS:
        return area_matches(rule.op, actual, rule.value)
    return matches(rule.op, actual, rule.value)


def area_matches(op: str | None, actual: Any, expected: Any) -> bool | None:
    """지역 비교. 조건이 시군구까지 정했는데 기업 시군구를 모르면 None (모름 ≠ 아니오)."""
    if not isinstance(actual, str) or op not in ("in", "not_in", "eq", "neq"):
        return None
    sido, sgg = split_area(actual)
    results: list[bool | None] = []
    for v in expected if isinstance(expected, list) else [expected]:
        if not isinstance(v, str):
            continue
        want_sido, want_sgg = split_area(v)
        if want_sido == NATIONWIDE:
            results.append(True)
        elif want_sido != sido:
            results.append(False)
        elif want_sgg is None:
            results.append(True)
        else:
            results.append(None if sgg is None else sgg == want_sgg)
    if True in results:
        inside: bool | None = True
    elif None in results:
        inside = None
    else:
        inside = False
    if inside is None:
        return None
    return inside if op in ("in", "eq") else not inside


def matches(op: str | None, actual: Any, expected: Any) -> bool | None:
    """조건이 말하는 상태에 기업 값이 해당하는가. 모르면 None."""
    if actual is None or op is None:
        return None
    if isinstance(actual, list):
        return _list_matches(op, actual, expected)
    if op == "between":
        if not isinstance(expected, list) or len(expected) != 2:
            return None
        lo, hi = expected
        return _num(actual) is not None and lo <= _num(actual) <= hi
    if op in ("lte", "gte"):
        a = _num(actual)
        if a is None or not isinstance(expected, int | float):
            return None
        return a <= expected if op == "lte" else a >= expected
    if op in ("in", "not_in"):
        values = expected if isinstance(expected, list) else [expected]
        inside = actual in values
        return inside if op == "in" else not inside
    if op in ("eq", "neq"):
        same = _same(actual, expected)
        return same if op == "eq" else not same
    return None


def _list_matches(op: str, actual: list, expected: Any) -> bool | None:
    """기업 값이 목록(보유 인증·이전 수혜 등)일 때."""
    if isinstance(expected, bool):  # 예: prior_support eq true = 이력 있음
        has = len(actual) > 0
        return has == expected if op == "eq" else has != expected
    values = expected if isinstance(expected, list) else [expected]
    overlap = bool(set(map(str, actual)) & set(map(str, values)))
    if op in ("in", "eq"):
        return overlap
    if op in ("not_in", "neq"):
        return not overlap
    return None


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b or a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return float(a) == float(b)
    return a == b


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    return float(v) if isinstance(v, int | float) else None
