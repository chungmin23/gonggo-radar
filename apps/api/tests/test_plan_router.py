"""계획서 준비·생성 요청 (API_SPEC 9-1·9-2, TC-PLN-01·02·03·12·13)."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from auth.deps import CurrentUser, get_current_user
from main import app
from plans.router import get_eligibility_judge, get_plan_enqueuer, get_plan_repo
from schemas.analysis_v1 import AnnouncementAnalysisRow
from shared.errors import not_found

FIXTURES = Path(__file__).parent / "fixtures"
ME = CurrentUser(id=uuid4(), is_anonymous=True)
COMPANY_UPDATED = "2026-12-17T01:00:00+00:00"
FULL_PLAN_INFO = {
    "item_name": "재고관리 SaaS",
    "budget": [{"item": "개발", "amount": 50_000_000}],
    "budget_total": 50_000_000,
}
ANSWERS = {"target_market_size": "국내 1,200억 원 (2025, 통계청)"}


def _analysis(**overrides) -> AnnouncementAnalysisRow:
    raw = json.loads((FIXTURES / "analysis-example-128244.json").read_text(encoding="utf-8"))
    return AnnouncementAnalysisRow.model_validate({**raw, **overrides})


class FakeRepo:
    def __init__(self, analysis=None, plan_info=None, plan=None):
        self._analysis = analysis
        self._company = {
            "id": 7,
            "owner_id": str(ME.id),
            "name": "에이랩",
            "updated_at": COMPANY_UPDATED,
            "plan_info": plan_info if plan_info is not None else {},
        }
        self.plan = plan
        self.created: list[dict] = []
        self.reset: list[tuple[int, dict]] = []

    def announcement(self, announcement_id):
        if announcement_id != 128244:
            raise not_found()
        return {"id": 128244, "title": "AI 초기창업", "detail_url": "https://example.com/128244"}

    def analysis(self, _announcement_id):
        return self._analysis

    def company(self, _user, company_id):
        if company_id != 7:
            raise not_found()
        return self._company

    def file_name(self, _file_id):
        return "서식모음.hwpx"

    def find_plan(self, _user, _company_id, _announcement_id):
        return self.plan

    def create_plan(self, row):
        self.created.append(row)
        return 57

    def reset_plan(self, plan_id, row):
        self.reset.append((plan_id, row))


class Judge:
    def __init__(self, overall="remediable", variant="예비창업자용"):
        self.overall, self.variant = overall, variant

    async def __call__(self, _analysis, _company):
        return {"overall": self.overall, "template_variant": self.variant}


@pytest.fixture
def setup():
    enqueued: list[int] = []

    async def enqueue(plan_id: int, _task) -> int:
        enqueued.append(plan_id)
        return 0

    def _setup(repo: FakeRepo, judge=None) -> tuple[TestClient, list[int]]:
        app.dependency_overrides[get_current_user] = lambda: ME
        app.dependency_overrides[get_plan_repo] = lambda: repo
        app.dependency_overrides[get_eligibility_judge] = lambda: judge or Judge()
        app.dependency_overrides[get_plan_enqueuer] = lambda: enqueue
        return TestClient(app), enqueued

    yield _setup
    app.dependency_overrides.clear()


def _prepare(client, announcement_id=128244, company_id=7):
    return client.get(
        "/v1/plans/prepare", params={"announcement_id": announcement_id, "company_id": company_id}
    )


def _create(client, **body):
    return client.post("/v1/plans", json={"announcement_id": 128244, "company_id": 7, **body})


# ---- 준비 ----


def test_prepare_designated_tc_pln_01(setup):
    client, _ = setup(FakeRepo(_analysis(), plan_info={"budget_total": 50_000_000}))
    body = _prepare(client).json()
    assert body["template"] == {
        "source": "designated",
        "ref": "5122",
        "label": "서식모음.hwpx",
        "variant": "예비창업자용",
        "blocked_reason": None,
        "default_notice": False,
        "detail_url": None,
    }
    assert [s["key"] for s in body["sections"]] == ["s1", "s2", "s3", "s4"]
    assert body["decision_steps"][0] == {"step": "designated", "result": "used"}
    assert body["prefilled"] == {"budget_total": 50_000_000}
    assert {(m["key"], m["scope"]) for m in body["missing_inputs"]} == {
        ("item_name", "profile"),
        ("budget", "profile"),
        ("target_market_size", "plan"),
    }
    assert body["eligibility"] == {"overall": "remediable"}
    assert body["existing_plan"] is None


def test_prepare_default_template_notice_tc_pln_02(setup):
    analysis = _analysis(
        template_source="default", template_ref=None, template_sections={"status": "not_found"}
    )
    client, _ = setup(FakeRepo(analysis))
    t = _prepare(client).json()["template"]
    assert (t["source"], t["ref"], t["default_notice"]) == ("default", "psst", True)
    assert t["label"] == "기본 양식 (PSST)"


def test_prepare_blocked_returns_reason_and_link(setup):
    analysis = _analysis(
        template_source="blocked",
        blocked_reason="parse_failed",
        template_sections={"status": "not_found"},
    )
    client, _ = setup(FakeRepo(analysis))
    body = _prepare(client).json()
    assert body["template"]["blocked_reason"] == "parse_failed"
    assert body["template"]["detail_url"] == "https://example.com/128244"
    assert body["sections"] == [] and body["missing_inputs"] == []


def test_prepare_requires_analysis(setup):
    client, _ = setup(FakeRepo(None))
    r = _prepare(client)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "ANALYSIS_REQUIRED")


def test_prepare_hides_other_company(setup):
    client, _ = setup(FakeRepo(_analysis()))
    assert _prepare(client, company_id=999).status_code == 404


def test_prepare_marks_existing_plan_stale_tc_pln_13(setup):
    plan = {
        "id": 57,
        "status": "done",
        "company_updated_at": "2026-12-16T00:00:00+00:00",
        "analyzed_hash": _analysis().analyzed_hash,
        "inputs": ANSWERS,
    }
    client, _ = setup(FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO, plan=plan))
    body = _prepare(client).json()
    assert body["existing_plan"] == {"plan_id": 57, "status": "done", "stale": True}
    assert body["missing_inputs"] == []  # 기존 계획서의 공고 전용 답은 다시 묻지 않음


# ---- 생성 요청 ----


def test_create_queues_plan(setup):
    repo = FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO)
    client, enqueued = setup(repo)
    r = _create(client, inputs=ANSWERS, owner_id=str(uuid4()))
    assert r.status_code == 202
    assert r.json() == {"plan_id": 57, "status": "queued", "queue_position": 0}
    assert enqueued == [57]
    row = repo.created[0]
    assert row["owner_id"] == str(ME.id)  # 바디의 owner_id는 무시
    assert (row["template_source"], row["variant"], row["status"]) == (
        "designated",
        "예비창업자용",
        "queued",
    )
    assert [s["key"] for s in row["sections_def"]] == ["s1", "s2", "s3", "s4"]
    assert row["inputs"] == ANSWERS
    assert row["company_updated_at"] == COMPANY_UPDATED
    assert row["eligibility_overall"] == "remediable"
    assert set(row["models"]) == {"generate", "evaluate"}


def test_create_default_template_adds_warning(setup):
    analysis = _analysis(
        template_source="default", template_ref=None, template_sections={"status": "not_found"}
    )
    plan_info = {
        **FULL_PLAN_INFO,
        **dict.fromkeys(
            [
                "item_name",
                "item_summary",
                "target_customer",
                "problem",
                "solution",
                "business_model",
                "founder_career",
            ],
            "x",
        ),
    }
    repo = FakeRepo(analysis, plan_info=plan_info)
    client, _ = setup(repo)
    assert _create(client).status_code == 202
    assert repo.created[0]["warnings"] == ["default_template"]
    assert repo.created[0]["template_ref"] == "psst"


def test_create_blocked_422(setup):
    analysis = _analysis(
        template_source="blocked",
        blocked_reason="parse_failed",
        template_sections={"status": "not_found"},
    )
    client, _ = setup(FakeRepo(analysis))
    r = _create(client)
    assert r.status_code == 422
    assert r.json()["error"] == {
        "code": "TEMPLATE_BLOCKED",
        "message": r.json()["error"]["message"],
        "details": {"blocked_reason": "parse_failed"},
    }


def test_create_inputs_missing_400(setup):
    client, _ = setup(FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO))
    r = _create(client)
    assert (r.status_code, r.json()["error"]["code"]) == (400, "INPUTS_MISSING")
    assert r.json()["error"]["details"]["keys"] == ["target_market_size"]


def test_create_eligibility_unmet_tc_pln_12(setup):
    repo = FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO)
    client, _ = setup(repo, Judge(overall="unmet"))
    r = _create(client, inputs=ANSWERS)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "ELIGIBILITY_UNMET")
    assert _create(client, inputs=ANSWERS, confirm_unmet=True).status_code == 202


def test_create_plan_exists_and_regenerate_tc_pln_13(setup):
    plan = {
        "id": 57,
        "status": "done",
        "company_updated_at": COMPANY_UPDATED,
        "analyzed_hash": "h",
        "inputs": {},
    }
    repo = FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO, plan=plan)
    client, enqueued = setup(repo)
    r = _create(client, inputs=ANSWERS)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "PLAN_EXISTS")
    assert _create(client, inputs=ANSWERS, regenerate=True).status_code == 202
    assert repo.created == [] and repo.reset[0][0] == 57 and enqueued == [57]


def test_regenerate_keeps_previous_plan_inputs_tc_pln_13(setup):
    """준비 화면은 기존 공고 전용 답을 다시 묻지 않으므로 바디가 비어도 다시 생성된다."""
    plan = {
        "id": 57,
        "status": "done",
        "company_updated_at": COMPANY_UPDATED,
        "analyzed_hash": "h",
        "inputs": ANSWERS,
    }
    repo = FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO, plan=plan)
    client, _ = setup(repo)
    assert _create(client, regenerate=True).status_code == 202
    assert repo.reset[0][1]["inputs"] == ANSWERS


def test_create_regenerate_while_running_is_busy(setup):
    plan = {
        "id": 57,
        "status": "running",
        "company_updated_at": COMPANY_UPDATED,
        "analyzed_hash": "h",
        "inputs": {},
    }
    client, _ = setup(FakeRepo(_analysis(), plan_info=FULL_PLAN_INFO, plan=plan))
    r = _create(client, inputs=ANSWERS, regenerate=True)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "PLAN_BUSY")
