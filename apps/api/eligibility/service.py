"""판정 서비스: DB에서 공고·분석·기업을 읽어 엔진에 넘긴다 (TRD 4-5 ⓪).

- 판정 결과는 저장하지 않는다 (요청마다 계산, 코드라 비용 없음)
- 계획서(C)와 분석 상태 API가 쓰는 "코드만" 판정도 여기서 제공한다 (LLM 의견 없음)
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from supabase import Client

from auth.deps import CurrentUser
from auth.ownership import get_readable_company
from eligibility.engine import evaluate
from schemas.analysis_v1 import AnnouncementAnalysisRow
from schemas.eligibility import EligibilityResponse
from shared.errors import ApiError, not_found

ANNOUNCEMENT_COLUMNS = "id,source,duplicate_of,detail_url,content_hash,apply_start,apply_end"


class EligibilityRepo(Protocol):
    def announcement(self, announcement_id: int) -> dict[str, Any] | None: ...
    def analysis(self, announcement_id: int) -> AnnouncementAnalysisRow | None: ...
    def company(self, user: CurrentUser, company_id: int) -> dict[str, Any]: ...
    def opinions(self, company_id: int, announcement_id: int) -> dict[str, dict[str, Any]]: ...
    def save_opinion(self, row: dict[str, Any]) -> None: ...


class SupabaseEligibilityRepo:
    def __init__(self, db: Client):
        self.db = db

    def announcement(self, announcement_id: int) -> dict[str, Any] | None:
        rows = (
            self.db.table("announcements")
            .select(ANNOUNCEMENT_COLUMNS)
            .eq("id", announcement_id)
            .limit(1)
            .execute()
            .data
        )
        return rows[0] if rows else None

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

    def opinions(self, company_id: int, announcement_id: int) -> dict[str, dict[str, Any]]:
        rows = (
            self.db.table("eligibility_opinions")
            .select("*")
            .eq("company_id", company_id)
            .eq("announcement_id", announcement_id)
            .execute()
            .data
            or []
        )
        return {r["rule_id"]: r for r in rows}

    def save_opinion(self, row: dict[str, Any]) -> None:
        self.db.table("eligibility_opinions").upsert(
            row, on_conflict="company_id,announcement_id,rule_id"
        ).execute()


def resolve_target(repo: EligibilityRepo, announcement_id: int) -> dict[str, Any]:
    """K-Startup이면 연결된 기업마당 공고로 판정 (API_SPEC 8-1)."""
    ann = repo.announcement(announcement_id)
    if ann is None:
        raise not_found()
    if ann["source"] == "kstartup":
        if not ann.get("duplicate_of"):
            raise ApiError(
                422,
                "ANALYSIS_NOT_SUPPORTED",
                "기업마당과 연결되지 않은 K-Startup 공고는 AI 분석·판정을 지원하지 않습니다.",
                details={"detail_url": ann["detail_url"]},
            )
        ann = repo.announcement(ann["duplicate_of"])
        if ann is None:
            raise not_found()
    return ann


def load_analysis(repo: EligibilityRepo, announcement: dict[str, Any]) -> AnnouncementAnalysisRow:
    analysis = repo.analysis(announcement["id"])
    if analysis is None:
        raise ApiError(409, "ANALYSIS_REQUIRED", "공고 분석을 먼저 실행해 주세요.")
    return analysis


def judge_code_only(
    analysis: AnnouncementAnalysisRow,
    announcement: Mapping[str, Any],
    company: Mapping[str, Any],
    company_id: int | None,
) -> EligibilityResponse:
    return evaluate(
        analysis,
        dict(announcement),
        dict(company),
        company_id=company_id,
        stale=analysis.analyzed_hash != announcement.get("content_hash"),
    )


# ---- 다른 모듈이 쓰는 판정 (의존성 주입용) ----


def plan_judge_factory(repo: EligibilityRepo):
    """plans/router.py의 EligibilityJudge: (분석, 기업) → {overall, template_variant 이름}."""

    async def judge(
        analysis: AnnouncementAnalysisRow, company: Mapping[str, Any]
    ) -> Mapping[str, Any] | None:
        import asyncio

        announcement = await asyncio.to_thread(repo.announcement, analysis.announcement_id)
        if announcement is None:
            return None
        result = judge_code_only(analysis, announcement, company, company.get("id"))
        return {
            "overall": result.overall,
            "template_variant": result.template_variant.name if result.template_variant else None,
        }

    return judge


def overall_judge_factory(repo: EligibilityRepo):
    """analysis/router.py의 OverallJudge: 상태 칸의 기업별 판정 배지 (코드만, LLM 없음)."""

    async def judge(
        analysis: dict[str, Any], announcement: dict[str, Any], company_id: int, user: CurrentUser
    ) -> str | None:
        import asyncio

        try:
            company = await asyncio.to_thread(repo.company, user, company_id)
        except ApiError:  # 남의 기업·없는 기업: 배지 없이
            return None
        row = AnnouncementAnalysisRow.model_validate(analysis)
        return judge_code_only(row, announcement, company, company_id).overall

    return judge
