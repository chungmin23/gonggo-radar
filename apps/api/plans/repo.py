"""계획서 라우터가 쓰는 DB 읽기·쓰기 (service role). 테스트는 같은 메서드를 가진 가짜로 바꾼다.

소유 확인은 auth/ownership.py를 거친다 (TRD 5장).
"""

from __future__ import annotations

from typing import Any, Protocol

from supabase import Client

from auth.deps import CurrentUser
from auth.ownership import get_readable_company
from schemas.analysis_v1 import AnnouncementAnalysisRow
from shared.errors import not_found


class PlanRepo(Protocol):
    def announcement(self, announcement_id: int) -> dict[str, Any]: ...
    def analysis(self, announcement_id: int) -> AnnouncementAnalysisRow | None: ...
    def company(self, user: CurrentUser, company_id: int) -> dict[str, Any]: ...
    def file_name(self, file_id: int) -> str | None: ...
    def find_plan(
        self, user: CurrentUser, company_id: int, announcement_id: int
    ) -> dict[str, Any] | None: ...
    def create_plan(self, row: dict[str, Any]) -> int: ...
    def reset_plan(self, plan_id: int, row: dict[str, Any]) -> None: ...


class SupabasePlanRepo:
    def __init__(self, db: Client):
        self.db = db

    def announcement(self, announcement_id: int) -> dict[str, Any]:
        rows = (
            self.db.table("announcements")
            .select("id,title,detail_url,summary,target")
            .eq("id", announcement_id)
            .limit(1)
            .execute()
            .data
        )
        if not rows:
            raise not_found()
        return rows[0]

    def analysis(self, announcement_id: int) -> AnnouncementAnalysisRow | None:
        rows = (
            self.db.table("announcement_analysis")
            .select("*")
            .eq("announcement_id", announcement_id)
            .limit(1)
            .execute()
            .data
        )
        return AnnouncementAnalysisRow.model_validate(rows[0]) if rows else None

    def company(self, user: CurrentUser, company_id: int) -> dict[str, Any]:
        return get_readable_company(self.db, user, company_id)

    def file_name(self, file_id: int) -> str | None:
        rows = self.db.table("announcement_files").select("name").eq("id", file_id).execute().data
        return rows[0]["name"] if rows else None

    def find_plan(
        self, user: CurrentUser, company_id: int, announcement_id: int
    ) -> dict[str, Any] | None:
        rows = (
            self.db.table("business_plans")
            .select("id,status,company_updated_at,analyzed_hash,inputs")
            .eq("owner_id", str(user.id))
            .eq("company_id", company_id)
            .eq("announcement_id", announcement_id)
            .limit(1)
            .execute()
            .data
        )
        return rows[0] if rows else None

    def create_plan(self, row: dict[str, Any]) -> int:
        return self.db.table("business_plans").insert(row).execute().data[0]["id"]

    def reset_plan(self, plan_id: int, row: dict[str, Any]) -> None:
        """다시 생성: 같은 행을 재사용하고 섹션 버전은 모두 지운다 (DATA_MODEL 3-10)."""
        self.db.table("plan_section_versions").delete().eq("plan_id", plan_id).execute()
        self.db.table("business_plans").update(row).eq("id", plan_id).execute()
