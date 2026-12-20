"""계획서 라우터가 쓰는 DB 읽기·쓰기 (service role). 테스트는 같은 메서드를 가진 가짜로 바꾼다.

소유 확인은 auth/ownership.py를 거친다 (TRD 5장).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from supabase import Client

from auth.deps import CurrentUser
from auth.ownership import get_owned_plan, get_readable_company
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
    def plan(self, user: CurrentUser, plan_id: int) -> dict[str, Any]: ...
    def versions(self, plan_id: int, section_key: str | None = None) -> list[dict[str, Any]]: ...
    def adopt(self, plan_id: int, section_key: str, version: int) -> None: ...
    def save_plan_info(
        self, user: CurrentUser, company_id: int, answers: dict[str, Any]
    ) -> str | None: ...
    def add_version(self, plan_id: int, row: dict[str, Any]) -> None: ...
    def update_plan(self, plan_id: int, fields: dict[str, Any]) -> None: ...
    def freshness(self, company_id: int, announcement_id: int) -> tuple[str | None, str | None]: ...
    def job(self, plan_id: int) -> PlanJob: ...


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
            .select(
                "id,status,company_updated_at,analyzed_hash,inputs,template_source,sections_edited,sections_def"
            )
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

    def plan(self, user: CurrentUser, plan_id: int) -> dict[str, Any]:
        return get_owned_plan(self.db, user, plan_id)

    def versions(self, plan_id: int, section_key: str | None = None) -> list[dict[str, Any]]:
        q = self.db.table("plan_section_versions").select("*").eq("plan_id", plan_id)
        if section_key is not None:
            q = q.eq("section_key", section_key)
        return q.order("version").execute().data

    def adopt(self, plan_id: int, section_key: str, version: int) -> None:
        """기존 채택 내리기 + 새 버전 올리기를 DB 함수 한 번(한 트랜잭션)으로 (DATA_MODEL 7-3)."""
        self.db.rpc(
            "adopt_section_version",
            {"p_plan_id": plan_id, "p_section_key": section_key, "p_version": version},
        ).execute()

    def save_plan_info(
        self, user: CurrentUser, company_id: int, answers: dict[str, Any]
    ) -> str | None:
        """내 기업이면 plan_info에 합쳐 저장하고 새 updated_at을 돌려준다.

        샘플·남의 기업이면 저장하지 않고 None.
        """
        rows = (
            self.db.table("company_profiles")
            .select("owner_id,plan_info")
            .eq("id", company_id)
            .execute()
            .data
        )
        if not rows or str(rows[0]["owner_id"]) != str(user.id):
            return None
        merged = {**(rows[0]["plan_info"] or {}), **answers}
        updated = (
            self.db.table("company_profiles")
            .update({"plan_info": merged})
            .eq("id", company_id)
            .execute()
            .data
        )
        return updated[0]["updated_at"]

    def add_version(self, plan_id: int, row: dict[str, Any]) -> None:
        self.db.table("plan_section_versions").insert({**row, "plan_id": plan_id}).execute()

    def update_plan(self, plan_id: int, fields: dict[str, Any]) -> None:
        self.db.table("business_plans").update(fields).eq("id", plan_id).execute()

    def freshness(self, company_id: int, announcement_id: int) -> tuple[str | None, str | None]:
        """다시 생성 권장 판단용: 기업 updated_at, 현재 분석 analyzed_hash."""
        company = (
            self.db.table("company_profiles")
            .select("updated_at")
            .eq("id", company_id)
            .execute()
            .data
        )
        analysis = (
            self.db.table("announcement_analysis")
            .select("analyzed_hash")
            .eq("announcement_id", announcement_id)
            .execute()
            .data
        )
        return (
            company[0]["updated_at"] if company else None,
            analysis[0]["analyzed_hash"] if analysis else None,
        )

    def job(self, plan_id: int) -> PlanJob:
        return SupabasePlanStore(self.db).load(plan_id)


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
    iteration: int = 0
    needs_info: list[dict[str, Any]] = field(default_factory=list)
    # 공고 평가표 전체 (작성 AI에게 보여 줌, criteria_list 형식)
    criteria: list[dict[str, Any]] = field(default_factory=list)


class PlanStore(Protocol):
    def load(self, plan_id: int) -> PlanJob: ...
    def set_step(self, plan_id: int, step: str, iteration: int) -> None: ...
    def add_version(self, plan_id: int, row: dict[str, Any]) -> None: ...
    def update_version(
        self, plan_id: int, section_key: str, version: int, fields: dict[str, Any]
    ) -> None: ...
    def cached_evaluation(self, plan_id: int, cache_key: str) -> dict[str, Any] | None: ...
    def section_rows(self, plan_id: int, section_key: str) -> list[dict[str, Any]]: ...
    def unfinished_plans(self) -> list[dict[str, Any]]: ...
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
            .select(
                "id,company_id,announcement_id,sections_def,inputs,models,prompt_version,"
                "iteration,needs_info"
            )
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
            .select("basic,evaluation_criteria")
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
            iteration=plan["iteration"],
            needs_info=plan["needs_info"] or [],
            criteria=criteria_list(basic[0].get("evaluation_criteria")) if basic else [],
        )


def criteria_list(evaluation_criteria: dict[str, Any] | None) -> list[dict[str, Any]]:
    """분석의 evaluation_criteria(단계별 항목) → 평가 항목 목록 (단계 이름을 붙여 한 줄로)."""
    value = (evaluation_criteria or {}).get("value") or {}
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "points": item.get("points"),
            "description": item.get("description"),
            "stage": stage.get("name"),
        }
        for stage in value.get("stages") or []
        for item in stage.get("items") or []
    ]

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

    def unfinished_plans(self) -> list[dict[str, Any]]:
        """시작 복구용: 대기·실행 중으로 남은 계획서 (오래된 것부터)."""
        return (
            self._plans()
            .select("id,status")
            .in_("status", ["queued", "running"])
            .order("id")
            .execute()
            .data
        )

    def section_rows(self, plan_id: int, section_key: str) -> list[dict[str, Any]]:
        return (
            self._versions()
            .select("version,text,adopted,code_checks,evaluation,scores")
            .eq("plan_id", plan_id)
            .eq("section_key", section_key)
            .order("version")
            .execute()
            .data
        )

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
