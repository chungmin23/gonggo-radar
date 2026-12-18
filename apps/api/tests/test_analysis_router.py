"""분석 API (API_SPEC 5-2, 6-1~6-3; FR-ANA-01·02·10·12·19; TC-ANA-12·13·14)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from analysis.router import get_analysis_repo, get_job_starter, get_overall_judge
from auth.deps import CurrentUser, get_current_user
from main import app
from tests.analysis_fakes import FakeAnalysisRepo

FIXTURES = Path(__file__).parent / "fixtures"
ME = CurrentUser(id=uuid4(), is_anonymous=True)


def _analysis_row(announcement_id: int, analyzed_hash: str = "h1") -> dict:
    row = json.loads((FIXTURES / "analysis-example-128244.json").read_text("utf-8"))
    row.update(announcement_id=announcement_id, analyzed_hash=analyzed_hash)
    return row


@pytest.fixture
def api():
    started: list[int] = []

    async def start(job_id: int) -> int:
        started.append(job_id)
        return len(started) - 1

    def _setup(repo: FakeAnalysisRepo, judge=None) -> tuple[TestClient, list[int]]:
        app.dependency_overrides[get_current_user] = lambda: ME
        app.dependency_overrides[get_analysis_repo] = lambda: repo
        app.dependency_overrides[get_job_starter] = lambda: start
        if judge:
            app.dependency_overrides[get_overall_judge] = lambda: judge
        return TestClient(app), started

    yield _setup
    app.dependency_overrides.clear()


def test_new_request_creates_job(api):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    client, started = api(repo)
    r = client.post("/v1/announcements/1/analysis")
    assert r.status_code == 202
    body = r.json()
    assert body["joined"] is False and body["status"] == "queued"
    assert started == [body["job_id"]]
    assert repo.jobs[body["job_id"]]["requested_by"] == str(ME.id)


def test_fresh_result_is_reused_without_job(api):
    """TC-ANA-13: 최신 결과 → 200, 작업·차감 없음."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h1")
    repo.analyses[1] = _analysis_row(1, "h1")
    client, started = api(repo)
    r = client.post("/v1/announcements/1/analysis")
    assert r.status_code == 200
    assert r.json() == {
        "status": "done",
        "announcement_id": 1,
        "job_id": None,
        "step": None,
        "joined": None,
        "queue_position": None,
    }
    assert started == [] and repo.jobs == {}


def test_concurrent_request_joins_existing_job(api):
    """TC-ANA-12: 같은 공고 두 번째 요청은 같은 작업에 합류."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    client, started = api(repo)
    first = client.post("/v1/announcements/1/analysis").json()
    repo.jobs[first["job_id"]].update(status="running", step="extract")
    second = client.post("/v1/announcements/1/analysis")
    assert second.status_code == 202
    assert second.json()["joined"] is True
    assert second.json()["job_id"] == first["job_id"]
    assert second.json()["step"] == "extract"
    assert len(repo.jobs) == 1 and len(started) == 1


def test_unique_violation_race_joins(api):
    """INSERT가 unique 위반(동시 요청)이면 다시 조회해 합류한다."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    other = repo.add_job(1, status="queued")
    repo.create_conflicts = 1
    real_active = repo.active_job
    calls = {"n": 0}

    def active_job(aid):  # 첫 조회 땐 아직 안 보였다가, 위반 후 보이는 상황
        calls["n"] += 1
        return None if calls["n"] == 1 else real_active(aid)

    repo.active_job = active_job
    client, started = api(repo)
    r = client.post("/v1/announcements/1/analysis")
    assert r.json()["joined"] is True and r.json()["job_id"] == other["id"]
    assert started == []


def test_stale_result_allows_force(api):
    """TC-ANA-14: 공고가 바뀌면 stale, force 요청으로 새 작업."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h2")
    repo.analyses[1] = _analysis_row(1, "h1")
    client, started = api(repo)
    state = client.get("/v1/announcements/1/analysis/state").json()
    assert state["state"] == "stale"
    result = client.get("/v1/announcements/1/analysis").json()
    assert result["stale"] is True
    r = client.post("/v1/announcements/1/analysis", json={"force": True})
    assert r.status_code == 202 and repo.jobs[r.json()["job_id"]]["force"] is True


def test_force_on_fresh_result_conflicts(api):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h1")
    repo.analyses[1] = _analysis_row(1, "h1")
    repo.add_job(1, status="done")
    client, _ = api(repo)
    r = client.post("/v1/announcements/1/analysis", json={"force": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"


def test_force_allowed_after_failed_job(api):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h1")
    repo.analyses[1] = _analysis_row(1, "h1")
    repo.add_job(1, status="failed", error_code="internal")
    client, _ = api(repo)
    assert client.post("/v1/announcements/1/analysis", json={"force": True}).status_code == 202


def test_kstartup_linked_analyses_bizinfo(api):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    repo.add_announcement(id=2, source="kstartup", duplicate_of=1)
    client, _ = api(repo)
    r = client.post("/v1/announcements/2/analysis")
    assert r.status_code == 202 and r.json()["announcement_id"] == 1
    assert client.get("/v1/announcements/2/analysis/state").json()["analysis_target_id"] == 1


def test_kstartup_alone_is_unsupported(api):
    """FR-ANA-12"""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=2, source="kstartup", detail_url="https://k-startup/2")
    client, _ = api(repo)
    r = client.post("/v1/announcements/2/analysis")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "ANALYSIS_NOT_SUPPORTED"
    assert r.json()["error"]["details"]["detail_url"] == "https://k-startup/2"
    assert client.get("/v1/announcements/2/analysis/state").json()["state"] == "unsupported"


def test_unknown_announcement_404(api):
    client, _ = api(FakeAnalysisRepo())
    assert client.post("/v1/announcements/9/analysis").status_code == 404
    assert client.get("/v1/announcements/9/analysis/state").status_code == 404
    assert client.get("/v1/announcements/9/analysis").status_code == 404
    assert client.get("/v1/analysis-jobs/9").status_code == 404


def test_requires_token():
    r = TestClient(app).post("/v1/announcements/1/analysis")
    assert r.status_code == 401


def test_job_status_lists_files_and_failure_link(api):
    """FR-ANA-02·11: 진행 단계·파일 상태, 실패면 사유와 원문 링크."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, detail_url="https://www.bizinfo.go.kr/x")
    repo.add_file(1, "공고문.hwpx", "u", parse_status="done")
    repo.add_file(1, "평가표.hwp", "u", parse_status="failed")
    job = repo.add_job(1, status="failed", error_code="parse_failed_all", error="파싱 실패")
    client, _ = api(repo)
    body = client.get(f"/v1/analysis-jobs/{job['id']}").json()
    assert body["steps"] == [
        "download",
        "parse",
        "segment",
        "extract",
        "verify",
        "template",
        "store",
    ]
    assert [f["parse_status"] for f in body["files"]] == ["done", "failed"]
    assert body["detail_url"] == "https://www.bizinfo.go.kr/x"
    assert body["error_code"] == "parse_failed_all"
    assert body["queue_position"] is None


def test_job_queue_position(api):
    repo = FakeAnalysisRepo()
    for i in (1, 2, 3):
        repo.add_announcement(id=i)
    repo.add_job(1, status="running")
    repo.add_job(2, status="queued")
    third = repo.add_job(3, status="queued")
    client, _ = api(repo)
    assert client.get(f"/v1/analysis-jobs/{third['id']}").json()["queue_position"] == 2


def test_state_transitions(api):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h1")
    client, _ = api(repo)
    url = "/v1/announcements/1/analysis/state"
    assert client.get(url).json()["state"] == "none"

    job = repo.add_job(1, status="running", step="parse")
    running = client.get(url).json()
    assert (running["state"], running["job_id"], running["step"]) == ("running", job["id"], "parse")

    repo.jobs[job["id"]].update(status="failed", error_code="download_failed", error="못 받음")
    failed = client.get(url).json()
    assert failed["state"] == "failed" and failed["error"] == "못 받음"

    repo.analyses[1] = _analysis_row(1, "h1")
    assert client.get(url).json()["state"] == "done"


def test_state_includes_company_overall_when_done(api):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h1")
    repo.analyses[1] = _analysis_row(1, "h1")
    seen = []

    async def judge(analysis, announcement, company_id, user):
        seen.append((announcement["id"], company_id, user.id == ME.id))
        return "remediable"

    client, _ = api(repo, judge)
    body = client.get("/v1/announcements/1/analysis/state?company_id=7").json()
    assert body["eligibility_overall"] == "remediable"
    assert seen == [(1, 7, True)]


def test_stalled_job_is_failed_and_new_request_allowed(api):
    """TRD 9장: heartbeat 10분 없음 → failed(stalled), 같은 공고 새 요청 가능."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    old = (datetime.now(UTC) - timedelta(minutes=11)).isoformat()
    stuck = repo.add_job(1, status="running", heartbeat_at=old)
    client, started = api(repo)
    r = client.post("/v1/announcements/1/analysis")
    assert r.status_code == 202 and r.json()["joined"] is False
    assert repo.jobs[stuck["id"]]["error_code"] == "stalled"


def test_result_matches_schema_and_lists_used_files(api):
    """FR-ANA-10: 공고 단위 결과를 그대로 돌려준다."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="h1")
    row = _analysis_row(1, "h1")
    used = repo.add_file(1, "공고문.hwpx", "u", doc_types=[{"lines": [1, 10], "type": "notice"}])
    repo.add_file(1, "안씀.xlsx", "u")
    row["source_file_ids"] = [used["id"]]
    repo.analyses[1] = row
    client, _ = api(repo)
    body = client.get("/v1/announcements/1/analysis").json()
    assert body["stale"] is False and body["schema_version"] == "v1"
    assert body["files"] == [
        {
            "file_id": used["id"],
            "name": "공고문.hwpx",
            "segments": [
                {"lines": [1, 10], "type": "notice", "variant": None, "duplicate_of": None}
            ],
        }
    ]
    assert body["eligibility_rules"]["status"] == "found"
