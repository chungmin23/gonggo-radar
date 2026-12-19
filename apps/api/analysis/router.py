"""분석 API (API_SPEC 5-2, 6-1~6-3, TRD 4-4 ⓪).

분석 결과는 공고 단위로 모든 사용자가 같이 쓴다 (FR-ANA-10).
그래서 작업·결과 조회에 소유 확인이 없다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Path, Query, Response, status

from analysis.pipeline import STEPS
from analysis.repo import AnalysisRepo, SupabaseAnalysisRepo
from auth.deps import CurrentUser, CurrentUserDep
from schemas.analysis_v1 import (
    AnalysisFile,
    AnalysisJob,
    AnalysisRequest,
    AnalysisRequestResult,
    AnalysisResponse,
    AnalysisState,
    FileSegment,
    JobFile,
)
from shared.db import get_db
from shared.errors import ApiError, not_found

router = APIRouter(tags=["analysis"])

STALL_AFTER = timedelta(minutes=10)  # heartbeat가 이만큼 없으면 멈춘 작업 (TRD 9장)

# (job_id) → 대기 순번. 기본은 공용 큐에 파이프라인을 넣는다 (테스트는 교체)
JobStarter = Callable[[int], Awaitable[int]]
# (분석 행, 분석 대상 공고, company_id, 사용자) → 공고 결과 (코드 판정, eligibility/service.py)
OverallJudge = Callable[[dict[str, Any], dict[str, Any], int, CurrentUser], Awaitable[str | None]]


def get_analysis_repo() -> AnalysisRepo:
    return SupabaseAnalysisRepo(get_db())


def get_job_starter() -> JobStarter:
    from analysis.pipeline import start_job

    return start_job


def get_overall_judge() -> OverallJudge:
    from eligibility.service import SupabaseEligibilityRepo, overall_judge_factory

    return overall_judge_factory(SupabaseEligibilityRepo(get_db()))


RepoDep = Annotated[AnalysisRepo, Depends(get_analysis_repo)]
StarterDep = Annotated[JobStarter, Depends(get_job_starter)]
JudgeDep = Annotated[OverallJudge, Depends(get_overall_judge)]
AnnouncementId = Annotated[int, Path(ge=1)]


async def _db[T](fn: Callable[..., T], *args: Any) -> T:
    return await asyncio.to_thread(fn, *args)


def _resolve_target(repo: AnalysisRepo, announcement_id: int) -> dict[str, Any]:
    """K-Startup이면 연결된 기업마당 공고가 분석 대상 (TRD 4-4 ⓪-2, FR-ANA-12)."""
    ann = repo.announcement(announcement_id)
    if ann is None:
        raise not_found()
    if ann["source"] == "kstartup":
        if not ann.get("duplicate_of"):
            raise ApiError(
                422,
                "ANALYSIS_NOT_SUPPORTED",
                "기업마당과 연결되지 않은 K-Startup 공고는 AI 분석을 지원하지 않습니다.",
                details={"detail_url": ann["detail_url"]},
            )
        target = repo.announcement(ann["duplicate_of"])
        if target is None:
            raise not_found()
        return target
    return ann


def _is_fresh(analysis: dict[str, Any] | None, target: dict[str, Any]) -> bool:
    return analysis is not None and analysis["analyzed_hash"] == target["content_hash"]


def _fail_stalled(repo: AnalysisRepo) -> None:
    repo.fail_stalled(datetime.now(UTC) - STALL_AFTER)


@router.post(
    "/v1/announcements/{announcement_id}/analysis",
    response_model=AnalysisRequestResult,
    responses={202: {"model": AnalysisRequestResult}},
)
async def request_analysis(
    announcement_id: AnnouncementId,
    user: CurrentUserDep,
    repo: RepoDep,
    start: StarterDep,
    response: Response,
    body: Annotated[AnalysisRequest | None, Body()] = None,
) -> AnalysisRequestResult:
    force = bool(body and body.force)
    target = await _db(_resolve_target, repo, announcement_id)
    tid = target["id"]
    analysis = await _db(repo.analysis, tid)

    if _is_fresh(analysis, target):
        latest = await _db(repo.latest_job, tid)
        if not force:
            return AnalysisRequestResult(status="done", announcement_id=tid)
        if not (latest and latest["status"] == "failed"):
            raise ApiError(409, "CONFLICT", "분석 결과가 이미 최신입니다.")

    await _db(_fail_stalled, repo)
    response.status_code = status.HTTP_202_ACCEPTED
    for _ in range(2):  # 동시 요청으로 unique 위반이면 그 작업에 합류 (TC-ANA-12)
        active = await _db(repo.active_job, tid)
        if active:
            return AnalysisRequestResult(
                status=active["status"],
                announcement_id=tid,
                job_id=active["id"],
                step=active["step"],
                joined=True,
            )
        job = await _db(repo.create_job, tid, str(user.id), force)
        if job is not None:
            position = await start(job["id"])
            return AnalysisRequestResult(
                status="queued",
                announcement_id=tid,
                job_id=job["id"],
                joined=False,
                queue_position=position,
            )
    raise ApiError(409, "CONFLICT", "분석 요청이 겹쳤습니다. 잠시 후 다시 시도해 주세요.")


@router.get("/v1/analysis-jobs/{job_id}", response_model=AnalysisJob)
async def get_job(
    job_id: Annotated[int, Path(ge=1)], _: CurrentUserDep, repo: RepoDep
) -> AnalysisJob:
    job = await _db(repo.job, job_id)
    if job is None:
        raise not_found()
    files = await _db(repo.files, job["announcement_id"])
    detail_url = None
    if job["status"] == "failed":
        ann = await _db(repo.announcement, job["announcement_id"])
        detail_url = ann["detail_url"] if ann else None
    return AnalysisJob(
        job_id=job["id"],
        announcement_id=job["announcement_id"],
        status=job["status"],
        step=job["step"],
        steps=list(STEPS),
        queue_position=await _db(repo.queue_position, job),
        files=[
            JobFile(
                file_id=f["id"],
                name=f["name"],
                parse_status=f["parse_status"],
                parent_file_id=f["parent_file_id"],
            )
            for f in files
        ],
        error_code=job["error_code"],
        error=job["error"],
        detail_url=detail_url,
        started_at=job["started_at"],
    )


@router.get("/v1/announcements/{announcement_id}/analysis", response_model=AnalysisResponse)
async def get_analysis(
    announcement_id: AnnouncementId, _: CurrentUserDep, repo: RepoDep
) -> AnalysisResponse:
    target = await _db(_resolve_target, repo, announcement_id)
    row = await _db(repo.analysis, target["id"])
    if row is None:
        raise not_found("분석 결과가 없습니다.")
    files = await _db(repo.files, target["id"])
    used = set(row["source_file_ids"])
    content = {k: v for k, v in row.items() if k in AnalysisResponse.model_fields}
    return AnalysisResponse.model_validate(
        {
            **content,
            "announcement_id": target["id"],
            "stale": not _is_fresh(row, target),
            "files": [
                AnalysisFile(
                    file_id=f["id"],
                    name=f["name"],
                    segments=[FileSegment.model_validate(s) for s in (f["doc_types"] or [])],
                )
                for f in files
                if f["id"] in used
            ],
        }
    )


@router.get("/v1/announcements/{announcement_id}/analysis/state", response_model=AnalysisState)
async def get_state(
    announcement_id: AnnouncementId,
    user: CurrentUserDep,
    repo: RepoDep,
    judge: JudgeDep,
    company_id: Annotated[int | None, Query(ge=1)] = None,
) -> AnalysisState:
    ann = await _db(repo.announcement, announcement_id)
    if ann is None:
        raise not_found()
    try:
        target = await _db(_resolve_target, repo, announcement_id)
    except ApiError as e:
        if e.code != "ANALYSIS_NOT_SUPPORTED":
            raise
        return AnalysisState(
            announcement_id=announcement_id, analysis_target_id=None, state="unsupported"
        )
    tid = target["id"]
    await _db(_fail_stalled, repo)
    active = await _db(repo.active_job, tid)
    analysis = await _db(repo.analysis, tid)
    base = {"announcement_id": announcement_id, "analysis_target_id": tid}

    if active:
        return AnalysisState(
            **base, state=active["status"], job_id=active["id"], step=active["step"]
        )
    if analysis is not None:
        overall = None
        if company_id is not None:
            overall = await judge(analysis, target, company_id, user)
        return AnalysisState(
            **base,
            state="done" if _is_fresh(analysis, target) else "stale",
            analyzed_at=analysis["analyzed_at"],
            eligibility_overall=overall,
        )
    latest = await _db(repo.latest_job, tid)
    if latest and latest["status"] == "failed":
        return AnalysisState(
            **base,
            state="failed",
            job_id=latest["id"],
            error_code=latest["error_code"],
            error=latest["error"],
        )
    return AnalysisState(**base, state="none")
