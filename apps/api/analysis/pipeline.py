"""분석 파이프라인: 큐에서 꺼낸 작업 1건을 단계별로 실행한다 (TRD 4-4).

단계마다 analysis_jobs.step·heartbeat_at을 갱신해 화면이 진행 상황을 보여 준다 (FR-ANA-02).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from analysis.download import DownloadError, SourceFile, fetch
from analysis.filetype import sniff
from analysis.repo import AnalysisRepo
from analysis.unzip import UnsafeZip, safe_unzip
from schemas.analysis_v1 import AnalysisWarning

logger = logging.getLogger(__name__)

STEPS = ("download", "parse", "segment", "extract", "verify", "template", "store")


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class JobFailed(Exception):
    """작업 전체 실패. code는 analysis_jobs.error_code 허용값."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


Refetcher = Callable[[str], Awaitable[list[SourceFile]]]


@dataclass
class JobState:
    job_id: int
    announcement: dict[str, Any]
    files: list[dict[str, Any]] = field(default_factory=list)  # 이번 작업에서 다룰 파일 행
    blobs: dict[int, bytes] = field(default_factory=dict)  # file_id → 원본 (이번 실행에서 받은 것)
    warnings: list[AnalysisWarning] = field(default_factory=list)
    fresh_urls: dict[tuple[str, int], str] | None = None  # 기업마당 재조회 결과 (공고당 1회)

    def warn(self, code: str, message: str, file_ids: list[int] | None = None) -> None:
        self.warnings.append(AnalysisWarning(code=code, message=message, file_ids=file_ids or []))


@dataclass
class PipelineDeps:
    repo: AnalysisRepo
    http: httpx.AsyncClient
    refetch: Refetcher  # source_id → 새 첨부 URL 목록 (기업마당 단건 재조회)


Step = Callable[[JobState, PipelineDeps], Awaitable[None]]


_EXT_RE = re.compile(r"\.([A-Za-z0-9]{1,8})$")


def storage_path(announcement_id: int, file_id: int, name: str) -> str:
    """{announcement_id}/{file_id}/file.{확장자} (DATA_MODEL 6-6).

    Supabase Storage는 한글 등 ASCII가 아닌 키를 거부한다 (InvalidKey, 2026-12-18 확인).
    원본 파일명은 announcement_files.name에 있으므로 경로에는 확장자만 남긴다.
    """
    m = _EXT_RE.search(name.strip())
    ext = m.group(1).lower() if m else "bin"
    return f"{announcement_id}/{file_id}/file.{ext}"


async def _db[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    return await asyncio.to_thread(fn, *args, **kwargs)


async def _set_step(state: JobState, deps: PipelineDeps, step: str) -> None:
    await _db(deps.repo.update_job, state.job_id, {"step": step, "heartbeat_at": now_iso()})


# ---- ① download ----


async def step_download(state: JobState, deps: PipelineDeps) -> None:
    ann = state.announcement
    rows = await _db(deps.repo.files, ann["id"])
    top = [f for f in rows if f["parent_file_id"] is None]
    if not top:
        raise JobFailed("download_failed", "공고에 첨부파일이 없습니다.")

    failed: list[tuple[dict[str, Any], DownloadError]] = []
    for f in top:
        try:
            data = await _fetch_with_refresh(state, deps, f)
        except DownloadError as e:
            failed.append((f, e))
            continue
        await _store_original(state, deps, f, data)

    for f, err in failed:
        await _db(deps.repo.update_file, f["id"], {"parse_status": "failed"})
        state.warn("file_failed", f"{f['name']} 다운로드 실패 ({err})", [f["id"]])
    if len(failed) == len(top):
        if all(e.expired for _, e in failed):
            raise JobFailed("download_expired", "첨부 다운로드 주소가 만료되어 받지 못했습니다.")
        raise JobFailed("download_failed", "첨부파일을 하나도 받지 못했습니다.")

    state.files = await _db(deps.repo.files, ann["id"])


async def _fetch_with_refresh(state: JobState, deps: PipelineDeps, f: dict[str, Any]) -> bytes:
    """만료(403 등)면 그 공고만 기업마당에서 재조회해 새 URL로 1회 다시 받는다.

    FR-ANA-16, TC-ANA-06.
    """
    if not f["source_url"]:
        raise DownloadError("다운로드 주소가 없습니다.")
    try:
        return await fetch(deps.http, f["source_url"])
    except DownloadError as e:
        if not (e.expired and state.announcement["source"] == "bizinfo"):
            raise
        if state.fresh_urls is None:  # 재조회는 공고당 한 번
            state.fresh_urls = await _fresh_urls(state, deps)
        new_url = state.fresh_urls.get((f["kind"], f["seq"]))
        if not new_url or new_url == f["source_url"]:
            raise
    data = await fetch(deps.http, new_url)
    await _db(deps.repo.update_file, f["id"], {"source_url": new_url})
    f["source_url"] = new_url
    return data


async def _fresh_urls(state: JobState, deps: PipelineDeps) -> dict[tuple[str, int], str]:
    try:
        files = await deps.refetch(state.announcement["source_id"])
    except DownloadError:
        return {}
    return {(sf.kind, sf.seq): sf.url for sf in files}


async def _store_original(
    state: JobState, deps: PipelineDeps, f: dict[str, Any], data: bytes
) -> None:
    file_hash = hashlib.sha256(data).hexdigest()
    state.blobs[f["id"]] = data
    if file_hash == f.get("file_hash") and f.get("storage_path"):
        return  # 같은 파일: 이전 파싱 결과를 그대로 쓴다 (② parse가 건너뜀)

    path = storage_path(f["announcement_id"], f["id"], f["name"])
    await _db(deps.repo.upload, path, data)
    await _db(
        deps.repo.update_file,
        f["id"],
        {
            "storage_path": path,
            "file_hash": file_hash,
            "parse_status": "pending",
            "parsed_text": None,
            "doc_types": None,
        },
    )
    if sniff(data) == "zip":
        await _unzip(state, deps, f, data)


async def _unzip(state: JobState, deps: PipelineDeps, parent: dict[str, Any], data: bytes) -> None:
    try:
        entries = await asyncio.to_thread(safe_unzip, data)
    except UnsafeZip as e:
        await _db(deps.repo.update_file, parent["id"], {"parse_status": "failed"})
        await _db(deps.repo.replace_children, parent, [])
        state.warn("file_failed", f"{parent['name']} 압축 해제 거부: {e}", [parent["id"]])
        return

    children = await _db(
        deps.repo.replace_children,
        parent,
        [
            {
                "seq": i,
                "name": e.name,
                "parse_status": "skipped" if e.skipped_reason else "pending",
            }
            for i, e in enumerate(entries)
        ],
    )
    # ZIP 자체는 문서가 아니므로 파싱 대상에서 뺀다
    await _db(deps.repo.update_file, parent["id"], {"parse_status": "skipped"})
    for row, entry in zip(children, entries, strict=True):
        if entry.skipped_reason:
            continue
        path = storage_path(parent["announcement_id"], row["id"], entry.name)
        await _db(deps.repo.upload, path, entry.data)
        await _db(
            deps.repo.update_file,
            row["id"],
            {"storage_path": path, "file_hash": hashlib.sha256(entry.data).hexdigest()},
        )
        state.blobs[row["id"]] = entry.data


# ---- ② parse ----

_SKIP_TYPES = {"xlsx", "docx", "pptx", "image"}  # 문서 본문이 아님: 이름만 제출서류 후보


async def step_parse(state: JobState, deps: PipelineDeps) -> None:
    """형식별 파서를 별도 프로세스로 실행해 parsed_text(줄 단위)를 저장한다 (FR-ANA-04·05).

    file_hash가 같아 parse_status가 done으로 남은 파일은 건너뛴다.
    """
    from analysis.parsers import PARSEABLE, run_parser

    for f in state.files:
        if f["parse_status"] != "pending" or not f["storage_path"]:
            continue
        data = state.blobs.get(f["id"])
        if data is None:
            data = await _db(deps.repo.download, f["storage_path"])
        kind = sniff(data)
        if kind in _SKIP_TYPES:
            await _set_parse(deps, f, "skipped")
            continue
        if kind not in PARSEABLE:
            await _set_parse(deps, f, "failed")
            state.warn("file_failed", f"{f['name']}: 읽을 수 없는 형식", [f["id"]])
            continue
        result = await run_parser(kind, data)
        if result.ok and result.lines:
            await _set_parse(deps, f, "done", "\n".join(result.lines))
        else:
            await _set_parse(deps, f, "failed")
            reason = "스캔본이라 글자가 없음" if result.code == "scanned" else result.message
            state.warn("file_failed", f"{f['name']} 파싱 실패 ({reason})", [f["id"]])
        await _db(deps.repo.update_job, state.job_id, {"heartbeat_at": now_iso()})

    state.files = await _db(deps.repo.files, state.announcement["id"], with_text=True)
    if not any(f["parse_status"] == "done" for f in state.files):
        raise JobFailed("parse_failed_all", "첨부 문서를 하나도 읽지 못했습니다.")


async def _set_parse(
    deps: PipelineDeps, f: dict[str, Any], status: str, text: str | None = None
) -> None:
    f["parse_status"] = status
    await _db(deps.repo.update_file, f["id"], {"parse_status": status, "parsed_text": text})


# ---- 실행 ----

# 단계는 순서대로 실행한다. 아직 없는 단계는 다음 커밋에서 추가한다.
PIPELINE: list[tuple[str, Step]] = [("download", step_download), ("parse", step_parse)]


async def run_job(
    job_id: int, deps: PipelineDeps, steps: list[tuple[str, Step]] | None = None
) -> None:
    repo = deps.repo
    job = await _db(repo.job, job_id)
    if job is None or job["status"] != "queued":
        return
    announcement = await _db(repo.announcement, job["announcement_id"])
    if announcement is None:
        return
    started = now_iso()
    await _db(
        repo.update_job,
        job_id,
        {"status": "running", "started_at": started, "heartbeat_at": started},
    )
    state = JobState(job_id=job_id, announcement=announcement)
    try:
        for name, step in steps or PIPELINE:
            await _set_step(state, deps, name)
            await step(state, deps)
        if (steps or PIPELINE)[-1][0] != "store":
            raise JobFailed("internal", "분석 단계가 아직 모두 준비되지 않았습니다.")
    except JobFailed as e:
        await _finish(repo, job_id, "failed", e.code, e.message)
        return
    except Exception:
        logger.exception("분석 작업 오류: job_id=%s", job_id)
        await _finish(repo, job_id, "failed", "internal", "분석 중 서버 오류가 발생했습니다.")
        return
    await _finish(repo, job_id, "done")


async def _finish(
    repo: AnalysisRepo,
    job_id: int,
    status: str,
    error_code: str | None = None,
    error: str | None = None,
) -> None:
    await _db(
        repo.update_job,
        job_id,
        {"status": status, "error_code": error_code, "error": error, "finished_at": now_iso()},
    )


async def run_job_default(job_id: int) -> None:
    """실제 의존성으로 작업 1건 실행 (큐가 부른다)."""
    from analysis.download import refetch_bizinfo_files
    from analysis.repo import SupabaseAnalysisRepo
    from shared.db import get_db
    from shared.settings import get_settings

    key = get_settings().DATA_GO_KR_KEY
    async with httpx.AsyncClient() as http:

        async def refetch(source_id: str) -> list[SourceFile]:
            return await refetch_bizinfo_files(http, key, source_id)

        await run_job(job_id, PipelineDeps(SupabaseAnalysisRepo(get_db()), http, refetch))


async def start_job(job_id: int) -> int:
    """공용 큐(분석 동시 2)에 넣고 대기 순번을 돌려준다."""
    from analysis.queue import analysis_queue

    return await analysis_queue.enqueue(job_id, lambda: run_job_default(job_id))
