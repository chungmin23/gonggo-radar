"""공용 작업 큐·다운로드 단계·재시작 복구 (FR-ANA-01·03·16·17, TC-ANA-06·07·09·11)."""

import asyncio
import hashlib
import io
import zipfile
from pathlib import Path

import httpx
import pytest

from analysis import download
from analysis.download import DownloadError, SourceFile, fetch, files_from_bizinfo_item
from analysis.pipeline import PipelineDeps, run_job, step_download
from analysis.queue import WorkQueue
from analysis.recovery import recover_analysis
from tests.analysis_fakes import FakeAnalysisRepo

ATTACHMENTS = Path(__file__).parent / "fixtures" / "attachments"
HWPX = (ATTACHMENTS / "PBLN_000000000128463_hwpx.hwpx").read_bytes()
PDF = (ATTACHMENTS / "PBLN_000000000128462_pdf.pdf").read_bytes()


# ---- 큐 ----


async def test_queue_runs_at_most_two_at_once():
    q = WorkQueue("analysis", 2)
    running = 0
    peak = 0

    def task():
        async def run():
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1

        return run

    positions = [await q.enqueue(i, task()) for i in range(5)]
    await q.drain()
    assert peak == 2
    assert positions == [0, 0, 1, 2, 3]


async def test_queue_keeps_running_after_failure():
    q = WorkQueue("analysis", 2)
    done = []

    async def boom():
        raise RuntimeError("x")

    async def ok():
        done.append(1)

    await q.enqueue(1, boom)
    await q.enqueue(2, ok)
    await q.drain()
    assert done == [1]


# ---- 다운로드 단계 ----


def _deps(repo, handler, refetch=None):
    async def no_refetch(_sid):
        return []

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return PipelineDeps(repo=repo, http=http, refetch=refetch or no_refetch)


def _state(repo, ann_id, job_id=1):
    from analysis.pipeline import JobState

    return JobState(job_id=job_id, announcement=repo.announcement(ann_id))


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for k, v in entries.items():
            zf.writestr(k, v)
    return buf.getvalue()


async def test_download_stores_original_with_hash():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    f = repo.add_file(1, "공고문.hwpx", "https://files/1")
    deps = _deps(repo, lambda req: httpx.Response(200, content=HWPX))
    state = _state(repo, 1)
    await step_download(state, deps)

    row = repo.file_rows[f["id"]]
    assert row["file_hash"] == hashlib.sha256(HWPX).hexdigest()
    assert row["storage_path"] == f"1/{f['id']}/file.hwpx"
    assert repo.storage[row["storage_path"]] == HWPX
    assert row["parse_status"] == "pending"
    assert state.blobs[f["id"]] == HWPX


async def test_download_same_hash_keeps_previous_parse():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    f = repo.add_file(
        1,
        "공고문.hwpx",
        "https://files/1",
        file_hash=hashlib.sha256(HWPX).hexdigest(),
        storage_path="1/100/공고문.hwpx",
        parse_status="done",
        parsed_text="이전 결과",
    )
    await step_download(_state(repo, 1), _deps(repo, lambda r: httpx.Response(200, content=HWPX)))
    assert repo.file_rows[f["id"]]["parse_status"] == "done"
    assert repo.storage == {}  # 다시 올리지 않음


async def test_download_same_hash_reprocesses_file_that_failed_before():
    """지난번에 읽지 못한 파일은 같은 파일이어도 다시 처리 (다시 분석 때 경고가 빠지지 않게)."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    f = repo.add_file(
        1,
        "포스터.pdf",
        "https://files/1",
        file_hash=hashlib.sha256(PDF).hexdigest(),
        storage_path="1/100/file.pdf",
        parse_status="failed",
    )
    await step_download(_state(repo, 1), _deps(repo, lambda r: httpx.Response(200, content=PDF)))
    assert repo.file_rows[f["id"]]["parse_status"] == "pending"  # ② parse가 다시 읽음


async def test_same_malicious_zip_is_refused_again_with_warning():
    """압축 해제를 거부했던 같은 ZIP도 다시 거부하고 경고를 남긴다."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    repo.add_file(1, "공고문.hwpx", "https://files/ok")
    evil = _zip({"../../etc/cron.d/x": b"boom"})
    z = repo.add_file(
        1,
        "evil.zip",
        "https://files/evil",
        kind="file",
        file_hash=hashlib.sha256(evil).hexdigest(),
        storage_path="1/2/file.zip",
        parse_status="failed",
    )

    def handler(req):
        return httpx.Response(200, content=evil if "evil" in str(req.url) else HWPX)

    state = _state(repo, 1)
    await step_download(state, _deps(repo, handler))
    assert repo.file_rows[z["id"]]["parse_status"] == "failed"
    assert [w.file_ids for w in state.warnings] == [[z["id"]]]
    assert "압축 해제 거부" in state.warnings[0].message


async def test_expired_url_refetches_once_and_retries():
    """TC-ANA-06: 403 → 기업마당 단건 재조회 → 새 URL로 1회 재시도, source_url 갱신."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, source_id="PBLN_1")
    a = repo.add_file(1, "공고문.hwpx", "https://files/old-a", kind="notice", seq=0)
    b = repo.add_file(1, "붙임.pdf", "https://files/old-b", kind="file", seq=0)
    refetched: list[str] = []

    async def refetch(source_id):
        refetched.append(source_id)
        return [
            SourceFile("notice", 0, "공고문.hwpx", "https://files/new-a"),
            SourceFile("file", 0, "붙임.pdf", "https://files/new-b"),
        ]

    def handler(req):
        if "old" in str(req.url):
            return httpx.Response(403, text="<html>forbidden</html>")
        return httpx.Response(200, content=HWPX if "new-a" in str(req.url) else PDF)

    await step_download(_state(repo, 1), _deps(repo, handler, refetch))
    assert refetched == ["PBLN_1"]  # 공고당 한 번만
    assert repo.file_rows[a["id"]]["source_url"] == "https://files/new-a"
    assert repo.file_rows[b["id"]]["source_url"] == "https://files/new-b"
    assert repo.file_rows[b["id"]]["file_hash"] == hashlib.sha256(PDF).hexdigest()


async def test_expired_everywhere_fails_with_download_expired():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    repo.add_file(1, "공고문.hwpx", "https://files/old")
    job = repo.add_job(1)

    async def refetch(_sid):
        return [SourceFile("notice", 0, "공고문.hwpx", "https://files/still-old")]

    deps = _deps(repo, lambda r: httpx.Response(403), refetch)
    await run_job(job["id"], deps)
    assert repo.jobs[job["id"]]["status"] == "failed"
    assert repo.jobs[job["id"]]["error_code"] == "download_expired"
    assert repo.jobs[job["id"]]["finished_at"]


async def test_one_file_fails_others_continue():
    """TC-ANA-07 (다운로드 부분): 실패 파일은 failed + warnings, 나머지는 진행."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    ok = repo.add_file(1, "공고문.hwpx", "https://files/ok")
    bad = repo.add_file(1, "평가표.hwp", "https://files/bad", kind="file")

    def handler(req):
        return httpx.Response(500) if "bad" in str(req.url) else httpx.Response(200, content=HWPX)

    state = _state(repo, 1)
    await step_download(state, _deps(repo, handler))
    assert repo.file_rows[bad["id"]]["parse_status"] == "failed"
    assert repo.file_rows[ok["id"]]["file_hash"]
    assert [w.code for w in state.warnings] == ["file_failed"]
    assert state.warnings[0].file_ids == [bad["id"]]


async def test_download_over_limit_is_rejected(monkeypatch):
    from analysis import download

    monkeypatch.setattr(download, "MAX_BYTES", 1000)
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    repo.add_file(1, "big.pdf", "https://files/big")
    job = repo.add_job(1)
    await run_job(
        job["id"], _deps(repo, lambda r: httpx.Response(200, content=b"%PDF" + b"0" * 5000))
    )
    assert repo.jobs[job["id"]]["error_code"] == "download_failed"


async def test_zip_is_unpacked_into_child_rows():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    z = repo.add_file(1, "붙임_일체.zip", "https://files/z", kind="file")
    blob = _zip({"서식/양식.hwpx": HWPX, "지침.pdf": PDF, "inner.zip": _zip({"a": b"a"})})
    state = _state(repo, 1)
    await step_download(state, _deps(repo, lambda r: httpx.Response(200, content=blob)))

    assert repo.file_rows[z["id"]]["parse_status"] == "skipped"
    children = [f for f in repo.file_rows.values() if f["parent_file_id"] == z["id"]]
    by_name = {c["name"]: c for c in children}
    assert set(by_name) == {"양식.hwpx", "지침.pdf", "inner.zip"}
    assert by_name["inner.zip"]["parse_status"] == "skipped"
    assert repo.storage[by_name["지침.pdf"]["storage_path"]] == PDF
    assert by_name["양식.hwpx"]["file_hash"] == hashlib.sha256(HWPX).hexdigest()
    assert by_name["양식.hwpx"]["source_url"] is None


async def test_malicious_zip_is_refused_and_server_keeps_going():
    """TC-ANA-09: `../` 경로 ZIP은 거부, 다른 파일로 작업 계속."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    repo.add_file(1, "공고문.hwpx", "https://files/ok")
    z = repo.add_file(1, "evil.zip", "https://files/evil", kind="file")
    evil = _zip({"../../etc/cron.d/x": b"boom"})

    def handler(req):
        return httpx.Response(200, content=evil if "evil" in str(req.url) else HWPX)

    state = _state(repo, 1)
    await step_download(state, _deps(repo, handler))
    assert repo.file_rows[z["id"]]["parse_status"] == "failed"
    assert not [f for f in repo.file_rows.values() if f["parent_file_id"] == z["id"]]
    assert "압축 해제 거부" in state.warnings[0].message


def test_files_from_real_bizinfo_item():
    import json

    data = json.loads(
        (Path(__file__).parent / "fixtures" / "bizinfo-response.json").read_text("utf-8")
    )
    item = data["response"]["body"]["items"]["item"][0]
    files = files_from_bizinfo_item(item)
    assert [(f.kind, f.seq) for f in files] == [("notice", 0), ("file", 0), ("file", 1)]
    assert all("downloadToken=" in f.url for f in files)


# ---- 재시작 복구 ----


async def test_recovery_fails_running_and_requeues_queued():
    """TC-ANA-11"""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    repo.add_announcement(id=2)
    running = repo.add_job(1, status="running")
    queued = repo.add_job(2, status="queued")
    done = repo.add_job(1, status="done")
    started: list[int] = []

    async def start(job_id):
        started.append(job_id)
        return 0

    await recover_analysis(repo, start)
    assert repo.jobs[running["id"]]["status"] == "failed"
    assert repo.jobs[running["id"]]["error_code"] == "server_restarted"
    assert started == [queued["id"]]
    assert repo.jobs[done["id"]]["status"] == "done"


async def test_job_skips_when_not_queued():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    job = repo.add_job(1, status="done")
    await run_job(job["id"], _deps(repo, lambda r: httpx.Response(500)))
    assert repo.jobs[job["id"]]["status"] == "done"


async def test_no_attachments_fails():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    job = repo.add_job(1)
    await run_job(job["id"], _deps(repo, lambda r: httpx.Response(200)))
    assert repo.jobs[job["id"]]["error_code"] == "download_failed"


# ---- 일시 오류 재시도 (E2E 12/19 E10) ----


def _flaky(*responses):
    """요청마다 차례로: 예외 클래스면 던지고, 숫자면 그 상태 코드로 응답. 호출 수를 센다."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        r = responses[min(calls["n"], len(responses) - 1)]
        calls["n"] += 1
        if isinstance(r, type):
            raise r("boom", request=request)
        return httpx.Response(r, content=b"ok" if r == 200 else b"")

    return handler, calls


@pytest.fixture
def no_backoff(monkeypatch):
    monkeypatch.setattr(download, "RETRY_BACKOFF_SECONDS", 0)


@pytest.mark.parametrize(
    "first", [httpx.RemoteProtocolError, httpx.ReadError, httpx.ConnectError, 502, 503]
)
async def test_transient_error_is_retried_once(no_backoff, first):
    handler, calls = _flaky(first, 200)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        assert await fetch(c, "https://x/f.hwpx") == b"ok"
    assert calls["n"] == 2


async def test_transient_error_twice_fails(no_backoff):
    handler, calls = _flaky(httpx.RemoteProtocolError, httpx.RemoteProtocolError)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        with pytest.raises(DownloadError, match="RemoteProtocolError"):
            await fetch(c, "https://x/f.hwpx")
    assert calls["n"] == 2  # 1회만 재시도


@pytest.mark.parametrize("first", [404, 403, httpx.ReadTimeout])
async def test_non_transient_error_is_not_retried(no_backoff, first):
    """4xx는 다시 받아도 같고(403은 새 URL로 따로 재시도), 시간 초과는 60초를 또 기다리지 않음."""
    handler, calls = _flaky(first, 200)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        with pytest.raises(DownloadError) as e:
            await fetch(c, "https://x/f.hwpx")
    assert calls["n"] == 1
    assert e.value.expired is (first == 403)
