"""소유 확인 (TRD 5장: 각 라우터에서 개별 구현 금지, API_SPEC 0-2).

남의 것·없는 것 모두 404 NOT_FOUND로 돌려 존재 여부를 숨긴다.
service role 클라이언트는 RLS를 우회하므로 여기서 반드시 owner_id를 비교한다.
"""

from typing import Any

from supabase import Client

from auth.deps import CurrentUser
from shared.errors import not_found


def _load_one(db: Client, table: str, row_id: int, columns: str) -> dict[str, Any] | None:
    if columns != "*":
        columns = f"{columns},owner_id"
    res = db.table(table).select(columns).eq("id", row_id).limit(1).execute()
    rows = res.data or []
    return rows[0] if rows else None


def _is_owner(row: dict[str, Any], user: CurrentUser) -> bool:
    return row.get("owner_id") is not None and str(row["owner_id"]) == str(user.id)


def get_readable_company(
    db: Client, user: CurrentUser, company_id: int, columns: str = "*"
) -> dict[str, Any]:
    """읽기: 내 기업 또는 공용 샘플(owner_id is null)."""
    row = _load_one(db, "company_profiles", company_id, columns)
    if row is None or not (row.get("owner_id") is None or _is_owner(row, user)):
        raise not_found()
    return row


def get_owned_company(
    db: Client, user: CurrentUser, company_id: int, columns: str = "*"
) -> dict[str, Any]:
    """쓰기: 내 기업만 (샘플은 사본을 만들어 고친다)."""
    row = _load_one(db, "company_profiles", company_id, columns)
    if row is None or not _is_owner(row, user):
        raise not_found()
    return row


def get_owned_plan(
    db: Client, user: CurrentUser, plan_id: int, columns: str = "*"
) -> dict[str, Any]:
    """계획서: 내 것만 읽기·쓰기."""
    row = _load_one(db, "business_plans", plan_id, columns)
    if row is None or not _is_owner(row, user):
        raise not_found()
    return row
