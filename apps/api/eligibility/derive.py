"""나이·업력 계산 (TRD 4-5 ②, TC-ELG-02). 저장하지 않고 판단 기준일로 매번 계산한다."""

from __future__ import annotations

from datetime import date
from typing import Any

from eligibility.refdate import _as_date


def full_age(birth: date, on: date) -> int:
    """만 나이: 생일이 지나야 한 살 (1997-12-25 → 2026-12-20에 28세)."""
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def business_age_years(founded: date, on: date) -> float:
    """업력(년). '3년 이내'는 3년을 하루라도 넘으면 아니므로 소수로 계산한다."""
    years = full_age(founded, on)
    anniversary = _shift_years(founded, years)
    nxt = _shift_years(founded, years + 1)
    return years + (on - anniversary).days / max((nxt - anniversary).days, 1)


def _shift_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 2월 29일
        return d.replace(year=d.year + n, day=28)


def company_age(company: dict[str, Any], on: date) -> float | None:
    """예비창업자는 업력 0 (TRD 4-5 ②). 개업일을 모르면 None."""
    if company.get("is_pre_founder") is True:
        return 0.0
    founded = _as_date(company.get("founded_at"))
    return business_age_years(founded, on) if founded else None


def founder_age(company: dict[str, Any], on: date) -> int | None:
    birth = _as_date(company.get("founder_birth"))
    return full_age(birth, on) if birth else None
