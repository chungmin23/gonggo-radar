"""자격 판정 API (API_SPEC 7-2·8-1·8-2; FR-ELG-01·14; TC-ELG-01·10)."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from auth.deps import CurrentUser, get_current_user
from eligibility.router import get_eligibility_repo
from main import app
from schemas.analysis_v1 import AnnouncementAnalysisRow
from shared.errors import not_found
from tests.test_eligibility_engine import A_SA, B_SA

FIXTURES = Path(__file__).parent / "fixtures"
ME = CurrentUser(id=uuid4(), is_anonymous=True)
OTHER = str(uuid4())


class FakeRepo:
    def __init__(self, analysis=True):
        raw = json.loads((FIXTURES / "analysis-example-128244.json").read_text("utf-8"))
        raw["announcement_id"] = 1
        self.announcements = {
            1: {
                "id": 1,
                "source": "bizinfo",
                "duplicate_of": None,
                "detail_url": "u1",
                "content_hash": raw["analyzed_hash"],
                "apply_start": "2026-12-20",
                "apply_end": "2027-01-15",
            },
            2: {
                "id": 2,
                "source": "kstartup",
                "duplicate_of": 1,
                "detail_url": "u2",
                "content_hash": "x",
            },
            3: {
                "id": 3,
                "source": "kstartup",
                "duplicate_of": None,
                "detail_url": "u3",
                "content_hash": "x",
            },
        }
        self.analyses = {1: AnnouncementAnalysisRow.model_validate(raw)} if analysis else {}
        self.companies = {
            10: {**A_SA, "id": 10, "owner_id": None},
            11: {**B_SA, "id": 11, "owner_id": None},
            12: {**B_SA, "id": 12, "owner_id": OTHER},
        }
        self.writes = 0

    def announcement(self, aid):
        return self.announcements.get(aid)

    def analysis(self, aid):
        return self.analyses.get(aid)

    def company(self, user, cid):
        row = self.companies.get(cid)
        if row is None or (row["owner_id"] is not None and row["owner_id"] != str(user.id)):
            raise not_found()
        return row

    def opinions(self, company_id, announcement_id):
        return {}

    def save_opinion(self, row):
        self.writes += 1


@pytest.fixture
def api():
    def _setup(repo):
        app.dependency_overrides[get_current_user] = lambda: ME
        app.dependency_overrides[get_eligibility_repo] = lambda: repo
        return TestClient(app)

    yield _setup
    app.dependency_overrides.clear()


def test_judge_sample_companies(api):
    """TC-ELG-01 (API): A사 소재지 보완 가능, B사 업력 극복 불가 → 공고 결과 극복 불가."""
    client = api(FakeRepo())
    a = client.post("/v1/eligibility", json={"announcement_id": 1, "company_id": 10}).json()
    by_rule = {c["rule_id"]: c for c in a["conditions"]}
    assert by_rule["r3"]["status"] == "remediable"
    assert a["template_variant"]["name"] == "예비창업자용"
    assert a["reference_date"] == {
        "value": "2026-12-20",
        "source": "notice_date",
        "label": "공고일 기준",
    }
    assert a["stale_analysis"] is False
    b = client.post("/v1/eligibility", json={"announcement_id": 1, "company_id": 11}).json()
    assert b["overall"] == "unmet"


def test_kstartup_linked_judges_bizinfo_analysis(api):
    r = api(FakeRepo()).post("/v1/eligibility", json={"announcement_id": 2, "company_id": 10})
    assert r.status_code == 200 and r.json()["announcement_id"] == 1


def test_errors(api):
    client = api(FakeRepo())
    assert (
        client.post("/v1/eligibility", json={"announcement_id": 9, "company_id": 10}).status_code
        == 404
    )
    assert (
        client.post("/v1/eligibility", json={"announcement_id": 1, "company_id": 12}).status_code
        == 404
    )  # 남의 기업
    r = client.post("/v1/eligibility", json={"announcement_id": 3, "company_id": 10})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "ANALYSIS_NOT_SUPPORTED")
    r = api(FakeRepo(analysis=False)).post(
        "/v1/eligibility", json={"announcement_id": 1, "company_id": 10}
    )
    assert (r.status_code, r.json()["error"]["code"]) == (409, "ANALYSIS_REQUIRED")


def test_preview_uses_unsaved_values_without_writes(api):
    """TC-ELG-10: 저장 전 매출 입력 → 예상 판정 변경, DB 쓰기 없음, LLM 호출 0."""
    repo = FakeRepo()
    client = api(repo)
    base = {k: v for k, v in B_SA.items() if k != "name"}
    before = client.post(
        "/v1/eligibility/preview", json={"announcement_id": 1, "profile": base}
    ).json()
    young = {**base, "founded_at": "2025-03-01", "owner_id": "무시됨", "id": 999}
    after = client.post(
        "/v1/eligibility/preview", json={"announcement_id": 1, "profile": young}
    ).json()
    assert before["overall"] == "unmet" and after["overall"] != "unmet"
    assert after["company_id"] is None
    assert "opinion_after_save" in after["warnings"]
    assert all(c.get("opinion") is None for c in after["conditions"])
    assert repo.writes == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"region": "서울특별시"},
        {"industry_ksic": "Z"},
        {"annual_revenue": -1},
        {"business_status": "open"},
    ],
)
def test_preview_rejects_values_db_would_reject(api, bad):
    r = api(FakeRepo()).post("/v1/eligibility/preview", json={"announcement_id": 1, "profile": bad})
    assert (r.status_code, r.json()["error"]["code"]) == (400, "INVALID_REQUEST")


def test_company_options(api):
    body = api(FakeRepo()).get("/v1/companies/options").json()
    assert {"code": "J", "label": "정보통신업"} in body["industry_ksic"]
    assert len(body["region"]) == 17
    assert {e["key"] for e in body["extra_fields"]} >= {"tax_delinquent", "certifications"}


def test_requires_token():
    assert (
        TestClient(app)
        .post("/v1/eligibility", json={"announcement_id": 1, "company_id": 10})
        .status_code
        == 401
    )
