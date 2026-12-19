"""② 조건 비교: 연산자 7종 (FR-ELG-02·10·12, TRD 4-5).

기업 값이 없으면 None(모름)을 돌려준다. 모르는 값을 "아니오"로 보지 않는다 (NFR-ELG-03).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from eligibility.derive import company_age, founder_age
from schemas.analysis_v1 import Rule

NOT_STARTED = "not_started"  # 예비창업자의 영업 상태 (저장값 아님, 비교에만)
_COLUMN_FIELDS = {
    "region": "region",
    "annual_revenue": "annual_revenue",
    "employee_count": "employee_count",
    "industry": "industry_ksic",
    "business_status": "business_status",
    "is_pre_founder": "is_pre_founder",
}


def company_value(rule: Rule, company: dict[str, Any], on: date) -> Any:
    """조건 필드에 해당하는 기업 값. 모르면 None."""
    f = rule.field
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
        return extra.get(rule.custom_key)
    return None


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
