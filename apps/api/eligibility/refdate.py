"""① 판단 기준일 (FR-ELG-11, TRD 4-5, TC-ELG-06).

공고가 정한 기준일 → 마감일 → 판정 당일(KST) 순서로 정한다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from schemas.analysis_v1 import ReferenceDate

Source = Literal["date", "notice_date", "deadline", "today"]
LABELS: dict[Source, str] = {
    "date": "공고 지정일 기준",
    "notice_date": "공고일 기준",
    "deadline": "마감일 기준",
    "today": "판정일(오늘) 기준",
}
KST = timedelta(hours=9)


def today_kst() -> date:
    return (datetime.now(UTC) + KST).date()


def _as_date(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def reference_date(
    ref: ReferenceDate | None, announcement: dict[str, Any], today: date | None = None
) -> tuple[date, Source]:
    today = today or today_kst()
    apply_start = _as_date(announcement.get("apply_start"))
    apply_end = _as_date(announcement.get("apply_end"))
    kind = ref.type if ref else "not_found"
    if kind == "date" and ref and ref.value:
        return ref.value, "date"
    if kind == "notice_date" and apply_start:
        return apply_start, "notice_date"
    # deadline, agreement_date(날짜를 모름), not_found, 공고일 없음 → 마감일 → 오늘
    if apply_end:
        return apply_end, "deadline"
    return today, "today"
