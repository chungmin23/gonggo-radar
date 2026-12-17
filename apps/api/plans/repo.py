"""계획서 라우터가 쓰는 DB 읽기·쓰기 (service role). 테스트는 같은 메서드를 가진 가짜로 바꾼다.

소유 확인은 auth/ownership.py를 거친다 (TRD 5장).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from supabase import Client

from auth.deps import CurrentUser
from auth.ownership import get_readable_company
from schemas.analysis_v1 import AnnouncementAnalysisRow, TemplateSection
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


# ---- 생성 그래프 (plans/graph.py) ----

# 허용 사실에 넣는 기업 정보. owner_id·answers 같은 내부 값은 프롬프트에 넣지 않는다
COMPANY_FACT_COLUMNS = (
    "name,is_pre_founder,founded_at,business_status,is_registered,region,"
    "annual_revenue,employee_count,industry_ksic,industry_text,extra_fields,plan_info,updated_at"
)


@dataclass(frozen=True)
class PlanJob:
    plan_id: int
    sections: list[TemplateSection]
    models: dict[str, str]  # {"generate": ..., "evaluate": ...}
    company: dict[str, Any]
    plan_info: dict[str, Any]
    inputs: dict[str, Any]
    announcement: dict[str, Any]  # 공고 기본 정보 (허용 사실)
    prompt_version: str


class PlanStore(Protocol):
    def load(self, plan_id: int) -> PlanJob: ...
    def set_step(self, plan_id: int, step: str, iteration: int) -> None: ...
    def add_version(self, plan_id: int, row: dict[str, Any]) -> None: ...
    def update_version(
        self, plan_id: int, section_key: str, version: int, fields: dict[str, Any]
    ) -> None: ...
    def cached_evaluation(self, plan_id: int, cache_key: str) -> dict[str, Any] | None: ...
    def finish(self, plan_id: int, needs_info: list[dict[str, Any]]) -> None: ...
    def fail(self, plan_id: int, error_code: str, error: str) -> None: ...


def _now() -> str:
    return datetime.now(UTC).isoformat()


class SupabasePlanStore:
    def __init__(self, db: Client):
        self.db = db

    def _plans(self) -> Any:
        return self.db.table("business_plans")

    def _versions(self) -> Any:
        return self.db.table("plan_section_versions")

    def load(self, plan_id: int) -> PlanJob:
        plan = (
            self._plans()
            .select("id,company_id,announcement_id,sections_def,inputs,models,prompt_version")
            .eq("id", plan_id)
            .single()
            .execute()
            .data
        )
        company = (
            self.db.table("company_profiles")
            .select(COMPANY_FACT_COLUMNS)
            .eq("id", plan["company_id"])
            .single()
            .execute()
            .data
        )
        announcement = (
            self.db.table("announcements")
            .select("title,organization,summary,target")
            .eq("id", plan["announcement_id"])
            .single()
            .execute()
            .data
        )
        basic = (
            self.db.table("announcement_analysis")
            .select("basic")
            .eq("announcement_id", plan["announcement_id"])
            .limit(1)
            .execute()
            .data
        )
        basic_value = ((basic[0].get("basic") or {}).get("value") or {}) if basic else {}
        plan_info = company.pop("plan_info", None) or {}
        company.pop("updated_at", None)
        return PlanJob(
            plan_id=plan_id,
            sections=[TemplateSection.model_validate(s) for s in plan["sections_def"]],
            models=plan["models"],
            company=company,
            plan_info=plan_info,
            inputs=plan["inputs"] or {},
            announcement={**announcement, **basic_value},
            prompt_version=plan["prompt_version"],
        )

    def set_step(self, plan_id: int, step: str, iteration: int) -> None:
        fields: dict[str, Any] = {
            "status": "running",
            "step": step,
            "iteration": iteration,
            "heartbeat_at": _now(),
        }
        if step == "load":
            fields["started_at"] = _now()
        self._plans().update(fields).eq("id", plan_id).execute()

    def add_version(self, plan_id: int, row: dict[str, Any]) -> None:
        self._versions().insert({**row, "plan_id": plan_id}).execute()

    def update_version(
        self, plan_id: int, section_key: str, version: int, fields: dict[str, Any]
    ) -> None:
        (
            self._versions()
            .update(fields)
            .eq("plan_id", plan_id)
            .eq("section_key", section_key)
            .eq("version", version)
            .execute()
        )

    def cached_evaluation(self, plan_id: int, cache_key: str) -> dict[str, Any] | None:
        rows = (
            self._versions()
            .select("evaluation,scores")
            .eq("plan_id", plan_id)
            .eq("eval_cache_key", cache_key)
            .not_.is_("evaluation", "null")
            .limit(1)
            .execute()
            .data
        )
        return rows[0] if rows else None

    def finish(self, plan_id: int, needs_info: list[dict[str, Any]]) -> None:
        self._plans().update(
            {
                "status": "done",
                "needs_info": needs_info,
                "finished_at": _now(),
                "heartbeat_at": _now(),
            }
        ).eq("id", plan_id).execute()

    def fail(self, plan_id: int, error_code: str, error: str) -> None:
        self._plans().update(
            {"status": "failed", "error_code": error_code, "error": error, "finished_at": _now()}
        ).eq("id", plan_id).execute()
