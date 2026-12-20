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
from analysis.extract import (
    GROUPS,
    OUTPUT_MODELS,
    GroupInput,
    build_input,
    classify_segment,
    criteria_hint,
    extract_group,
    guideline_referenced,
)
from analysis.filetype import sniff
from analysis.prompts import PROMPT_VERSION
from analysis.repo import AnalysisRepo
from analysis.segment import FileDoc, Segment, segment_files
from analysis.store import build_row
from analysis.template import TemplateDecision, decide
from analysis.unzip import UnsafeZip, safe_unzip
from analysis.verify import VERIFIERS, TextIndex, VerifyReport, count_exclusions, exclusion_cues
from llm.client import CallContext
from schemas.analysis_v1 import AnalysisWarning
from schemas.common import unverified_extraction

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
    docs: list[FileDoc] = field(default_factory=list)  # 파싱된 파일 + 구간
    inputs: dict[str, GroupInput] = field(default_factory=dict)
    outputs: dict[str, dict[str, Any] | None] = field(default_factory=dict)
    template: TemplateDecision | None = None

    def ctx(self, prompt_version: str) -> CallContext:
        return CallContext(
            prompt_version=prompt_version,
            announcement_id=self.announcement["id"],
            job_id=self.job_id,
        )

    def warn(self, code: str, message: str, file_ids: list[int] | None = None) -> None:
        self.warnings.append(AnalysisWarning(code=code, message=message, file_ids=file_ids or []))


@dataclass
class PipelineDeps:
    repo: AnalysisRepo
    http: httpx.AsyncClient
    refetch: Refetcher  # source_id → 새 첨부 URL 목록 (기업마당 단건 재조회)
    llm: Any = None  # llm/client.py의 LLMClient (테스트는 가짜)
    model_small: str = "gpt-6-luna"  # 구간 분류 보조 (LLM_SMALL)
    model_main: str = "gpt-6-luna"  # 추출 (LLM_MAIN)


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
    if file_hash == f.get("file_hash") and f.get("storage_path") and f["parse_status"] != "failed":
        return  # 같은 파일: 이전 파싱 결과를 그대로 쓴다 (② parse가 건너뜀)
    # 지난번에 읽지 못한 파일은 같은 파일이어도 다시 처리해 file_failed 경고를 다시 남긴다.
    # 건너뛰면 다시 분석한 결과에서 '읽지 못한 첨부' 경고가 빠진다 (E2E 12/20 11차)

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

    file_hash가 같아 parse_status가 done으로 남은 파일은 건너뛴다. 지난번에 읽지 못한(failed)
    파일은 이번 작업에서 이미 경고를 남긴 경우(다운로드 실패·압축 해제 거부)가 아니면 다시 읽는다.
    압축 파일 안의 파일은 압축 파일이 같으면 ① download를 건너뛰므로 여기서 다시 읽힌다.
    """
    from analysis.parsers import PARSEABLE, run_parser

    warned = {fid for w in state.warnings if w.code == "file_failed" for fid in w.file_ids}
    for f in state.files:
        retry = f["parse_status"] == "failed" and f["id"] not in warned
        if (f["parse_status"] != "pending" and not retry) or not f["storage_path"]:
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


# ---- ③ segment ----


async def step_segment(state: JobState, deps: PipelineDeps) -> None:
    """규칙으로 나누고 애매한 구간만 LLM_SMALL (FR-ANA-06). 이전 결과(doc_types)가 있으면 재사용."""
    ctx = state.ctx(PROMPT_VERSION)

    async def classify(name: str, head: list[str]):
        return await classify_segment(deps.llm, deps.model_small, ctx, name, head)

    fresh: list[FileDoc] = []
    for f in state.files:
        if f["parse_status"] != "done" or not f.get("parsed_text"):
            continue
        doc = FileDoc(f["id"], f["name"], f["kind"], f["parsed_text"].split("\n"))
        if f.get("doc_types"):
            doc.segments = [
                Segment(
                    f["id"],
                    s["lines"][0],
                    s["lines"][1],
                    s["type"],
                    s.get("variant"),
                    s.get("duplicate_of"),
                )
                for s in f["doc_types"]
            ]
        else:
            fresh.append(doc)
        state.docs.append(doc)
    if fresh:
        await segment_files(fresh, classify if deps.llm else None)
        # 새로 나눈 파일과 이전 파일 사이 중복도 다시 본다
        from analysis.segment import mark_duplicates

        mark_duplicates(state.docs)
    for d in state.docs:
        await _db(
            deps.repo.update_file, d.file_id, {"doc_types": [s.to_json() for s in d.segments]}
        )


# ---- ④ extract ----


async def step_extract(state: JobState, deps: PipelineDeps) -> None:
    include_guideline = guideline_referenced(state.docs)
    if include_guideline and any(s.type == "guideline" for d in state.docs for s in d.segments):
        state.warn(
            "guideline_referenced", "공고문에 '시행지침 참조' 문구가 있어 지침 파일을 포함했습니다."
        )
    for g in GROUPS:
        inp = build_input(g, state.docs, include_guideline)
        state.inputs[g] = inp
        if inp.truncated:
            state.warn(
                "input_truncated", f"분량이 많아 {g} 추출에서 우선순위가 낮은 구간 일부를 뺐습니다."
            )

    async def run(group: str, extra: str | None = None) -> None:
        state.outputs[group] = await _extract(state, deps, group, extra=extra)

    async def evaluation_then_template() -> None:
        await run("evaluation")
        await run("template", extra=_criteria_extra(state))

    await asyncio.gather(
        run("basic"), run("eligibility"), run("documents"), evaluation_then_template()
    )


def _criteria_extra(state: JobState) -> str:
    ev = state.outputs.get("evaluation")
    with unverified_extraction():  # 근거 검증 전 원본이라 근거 없는 found가 있을 수 있음 (N12)
        model = OUTPUT_MODELS["evaluation"].model_validate(ev) if ev else None
    return criteria_hint(model)  # type: ignore[arg-type]


async def _extract(
    state: JobState,
    deps: PipelineDeps,
    group: str,
    *,
    extra: str | None = None,
    feedback: str | None = None,
    note: str | None = None,
) -> dict[str, Any] | None:
    inp = state.inputs[group]
    if inp.empty:
        return None
    try:
        out = await extract_group(
            deps.llm,
            deps.model_main,
            group,
            inp,
            state.ctx(PROMPT_VERSION),
            extra=extra,
            feedback=feedback,
            note=note,
        )
    except Exception as e:  # 형식 오류·호출 실패: 검증 단계에서 1회 다시 추출
        logger.warning("추출 실패 job=%s group=%s: %s", state.job_id, group, e)
        return None
    return out.model_dump(mode="json")


# ---- ⑤ verify ----


async def step_verify(state: JobState, deps: PipelineDeps) -> None:
    """근거 검증 → 실패 그룹만 1회 재추출 → 그래도 실패한 값은 버리고 warnings (FR-ANA-08)."""
    index = TextIndex(state.docs)
    for group in GROUPS:
        inp = state.inputs[group]
        if inp.empty:
            continue
        out = state.outputs.get(group)
        report = VerifyReport()
        checked = VERIFIERS[group](out, index, inp.file_ids, report) if out else None
        retried = checked is None or bool(report.invalid)
        if retried:
            feedback = "\n".join(report.invalid[:30]) or "- (이전 답의 형식이 맞지 않았다)"
            extra = _criteria_extra(state) if group == "template" else None
            retry = await _extract(state, deps, group, extra=extra, feedback=feedback)
            report = VerifyReport()
            checked = VERIFIERS[group](retry, index, inp.file_ids, report) if retry else None
        if checked is None:
            state.outputs[group] = None
            state.warn("extract_failed", f"{group} 추출 실패 (형식 오류)")
            continue
        if group == "eligibility" and not retried:  # 재추출은 그룹당 1회까지
            checked, report = await _recheck_exclusions(state, deps, index, checked, report)
        state.outputs[group] = OUTPUT_MODELS[group].model_validate(checked).model_dump(mode="json")
        if report.dropped:
            state.warn(
                "evidence_invalid", f"근거를 확인하지 못해 뺀 값: {'; '.join(report.dropped[:5])}"
            )
        if report.downgraded:
            state.warn("rule_normalized", "; ".join(report.downgraded[:5]))
        for c in checked.get("conflicts") or []:
            state.warn("file_conflict", c["message"], c.get("file_ids") or [])
        await _db(deps.repo.update_job, state.job_id, {"heartbeat_at": now_iso()})


async def _recheck_exclusions(
    state: JobState, deps: PipelineDeps, index: TextIndex, checked: dict, report: VerifyReport
) -> tuple[dict, VerifyReport]:
    """원문에 제외·제한 대상이 있는데 제외 조건이 0개면 1회 다시 뽑는다 (E2E 12/20 N1).

    같은 공고가 실행마다 제외 조건 11개 → 0개로 달라진 일이 있었다. 다시 뽑은 결과에 제외 조건이
    있을 때만 바꾸고, 그래도 없으면 원래 결과를 두고 경고를 남긴다.
    """
    if count_exclusions(checked) > 0:
        return checked, report
    inp = state.inputs["eligibility"]
    cues = exclusion_cues(inp.text)
    if not cues:
        return checked, report
    note = (
        "원문에 신청 제외·제한 대상이 있는데 이전 답에 kind=exclusion 조건이 하나도 없었다. "
        "아래 줄을 포함해 제외·제한 대상을 빠짐없이 kind=exclusion 조건으로 넣고, "
        "신청 자격 조건(kind=eligibility)도 그대로 유지하라.\n" + "\n".join(cues)
    )
    retry = await _extract(state, deps, "eligibility", note=note)
    retry_report = VerifyReport()
    retried = VERIFIERS["eligibility"](retry, index, inp.file_ids, retry_report) if retry else None
    if retried is not None and count_exclusions(retried) > 0:
        return retried, retry_report
    state.warn(
        "exclusions_missing",
        "원문에 신청 제외·제한 대상 표현이 있지만 제외 조건을 찾지 못했습니다. 원문을 확인하세요.",
    )
    return checked, report


# ---- ⑥ template · ⑦ store ----


async def step_template(state: JobState, deps: PipelineDeps) -> None:
    from schemas.analysis_v1 import TemplateSections

    out = state.outputs.get("template")
    extracted = TemplateSections.model_validate(out["template_sections"]) if out else None
    failed = [f for f in state.files if f["parse_status"] == "failed"]
    state.template = decide(extracted, out["plan_required"] if out else None, state.docs, failed)


def _missing(state: JobState) -> str:
    """입력이 없던 칸: 읽지 못한 파일이 있으면 unavailable(확인 불가), 아니면 not_found."""
    failed = any(f["parse_status"] == "failed" for f in state.files)
    return "unavailable" if failed else "not_found"


async def step_store(state: JobState, deps: PipelineDeps) -> None:
    missing = {"status": _missing(state), "value": None, "evidence": []}
    o = state.outputs
    t = state.template
    assert t is not None
    content = {
        "basic": (o.get("basic") or {}).get("basic") or missing,
        "eligibility_rules": (o.get("eligibility") or {}).get("eligibility_rules")
        or {"status": missing["status"]},
        "preferences": (o.get("eligibility") or {}).get("preferences"),
        "evaluation_criteria": (o.get("evaluation") or {}).get("evaluation_criteria") or missing,
        "template_sections": t.sections.model_dump(mode="json"),
        "template_source": t.source,
        "template_ref": t.ref,
        "blocked_reason": t.blocked_reason,
        "required_documents": (o.get("documents") or {}).get("required_documents") or missing,
    }
    used = [fid for inp in state.inputs.values() for fid in inp.file_ids]
    row = build_row(
        announcement=state.announcement,
        job_id=state.job_id,
        content=content,
        source_file_ids=used,
        models={"classify": deps.model_small, "extract": deps.model_main},
        prompt_version=PROMPT_VERSION,
        warnings=state.warnings,
    )
    await _db(deps.repo.save_analysis, row)


# ---- 실행 ----

# 단계는 순서대로 실행한다 (TRD 4-4 ①~⑦)
PIPELINE: list[tuple[str, Step]] = [
    ("download", step_download),
    ("parse", step_parse),
    ("segment", step_segment),
    ("extract", step_extract),
    ("verify", step_verify),
    ("template", step_template),
    ("store", step_store),
]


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
    from llm.client import get_llm
    from shared.db import get_db
    from shared.settings import get_settings

    settings = get_settings()
    key = settings.DATA_GO_KR_KEY
    async with httpx.AsyncClient() as http:

        async def refetch(source_id: str) -> list[SourceFile]:
            return await refetch_bizinfo_files(http, key, source_id)

        deps = PipelineDeps(
            SupabaseAnalysisRepo(get_db()),
            http,
            refetch,
            llm=get_llm(),
            model_small=settings.LLM_SMALL,
            model_main=settings.LLM_MAIN,
        )
        await run_job(job_id, deps)


async def start_job(job_id: int) -> int:
    """공용 큐(분석 동시 2)에 넣고 대기 순번을 돌려준다."""
    from analysis.queue import analysis_queue

    return await analysis_queue.enqueue(job_id, lambda: run_job_default(job_id))
