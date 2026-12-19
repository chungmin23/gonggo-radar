"""자격 판정 API (API_SPEC 7-2·8-1·8-2; FR-ELG-01·14; TC-ELG-01·10)."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from auth.deps import CurrentUser, get_current_user
from eligibility import opinion as opinion_mod
from eligibility.router import get_eligibility_repo, get_opinion_llm
from main import app
from schemas.analysis_v1 import AnnouncementAnalysisRow
from schemas.eligibility import OpinionOut
from shared.errors import not_found
from tests.test_eligibility_engine import A_SA, B_SA

FIXTURES = Path(__file__).parent / "fixtures"
ME = CurrentUser(id=uuid4(), is_anonymous=True)
OTHER = str(uuid4())
UPDATED = "2026-12-18T00:00:00+00:00"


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
            10: {**A_SA, "id": 10, "owner_id": None, "updated_at": UPDATED},
            11: {**B_SA, "id": 11, "owner_id": None, "updated_at": UPDATED},
            12: {**B_SA, "id": 12, "owner_id": OTHER, "updated_at": UPDATED},
        }
        self.writes = 0
        self.saved: dict[tuple, dict] = {}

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
        return {k[2]: v for k, v in self.saved.items() if k[:2] == (company_id, announcement_id)}

    def save_opinion(self, row):
        self.writes += 1
        self.saved[(row["company_id"], row["announcement_id"], row["rule_id"])] = dict(row)


class OpinionLLM:
    """정성 의견 가짜 LLM. 호출마다 내용이 달라도 판정 상태는 같아야 한다 (TC-ELG-08)."""

    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    async def chat_structured(self, *, purpose, model, messages, response_model, ctx=None, **kw):
        assert purpose == "eligibility_opinion" and response_model is OpinionOut
        self.calls += 1
        if self.fail:
            raise RuntimeError("LLM down")
        leaning = ["likely_met", "likely_unmet", "unclear"][self.calls % 3]
        return OpinionOut(
            leaning=leaning, reason=f"의견 {self.calls}", company_fields=["plan_info.item"]
        )


@pytest.fixture
def api():
    def _setup(repo, llm=None):
        app.dependency_overrides[get_current_user] = lambda: ME
        app.dependency_overrides[get_eligibility_repo] = lambda: repo
        app.dependency_overrides[get_opinion_llm] = lambda: (llm or OpinionLLM(), "small-model")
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
        {"company_size": "small_business"},
        {"region": "대구", "region_sigungu": "경주시"},  # 시도와 맞지 않는 시군구
        {"region_sigungu": "동구"},  # 시도 없이 시군구
        {"founder_region": "Seoul"},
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
    assert body["sigungu"]["경북"][:2] == ["포항시", "경주시"] and body["sigungu"]["세종"] == []
    assert {"value": "micro", "label": "소상공인"} in body["company_size"]


def test_preview_accepts_new_company_fields(api):
    profile = {**A_SA, "region": "대구", "region_sigungu": "동구", "company_size": "micro"}
    profile |= {"founder_region": "경북", "founder_sigungu": "경주시"}
    r = api(FakeRepo()).post(
        "/v1/eligibility/preview", json={"announcement_id": 1, "profile": profile}
    )
    assert r.status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        {"region": "대구", "region_sigungu": "경주시"},
        {"region_sigungu": "동구"},
        {"founder_region": "경북", "founder_sigungu": "강남구"},
        {"company_size": "tiny"},
    ],
)
def test_validate_rejects_bad_company_fields(api, bad):
    r = api(FakeRepo()).post("/v1/companies/validate", json=bad)
    assert (r.status_code, r.json()["error"]["code"]) == (400, "INVALID_REQUEST")


def test_validate_reports_sigungu_field(api):
    bad = {"founder_region": "경북", "founder_sigungu": "강남구"}
    errors = api(FakeRepo()).post("/v1/companies/validate", json=bad).json()["error"]["details"]
    assert [e["loc"] for e in errors["errors"]] == [["body", "founder_sigungu"]]


def test_validate_accepts_standard_values(api):
    ok = {"name": "B사", "region": "서울", "region_sigungu": "금천구", "company_size": "small"}
    ok |= {"founder_region": "경기", "founder_sigungu": "성남시", "id": 3}
    assert api(FakeRepo()).post("/v1/companies/validate", json=ok).json() == {"ok": True}
    r = api(FakeRepo()).post("/v1/companies/validate", json={"region": "세종"})
    assert r.status_code == 200


def test_judge_treats_mismatched_sigungu_as_unknown():
    from shared.ksic import drop_invalid_sigungu

    row = {"region": "대구", "region_sigungu": "경주시"}
    row |= {"founder_region": "경북", "founder_sigungu": "경주시"}
    assert drop_invalid_sigungu(row) == {**row, "region_sigungu": None}


def test_requires_token():
    assert (
        TestClient(app)
        .post("/v1/eligibility", json={"announcement_id": 1, "company_id": 10})
        .status_code
        == 401
    )


# ---- 정성 의견 + 캐시 (FR-ELG-07·13) ----


def _post(client, company_id=10):
    return client.post(
        "/v1/eligibility", json={"announcement_id": 1, "company_id": company_id}
    ).json()


def test_qualitative_gets_opinion_but_stays_unknown(api):
    repo = FakeRepo()
    body = _post(api(repo, OpinionLLM()))
    r5 = next(c for c in body["conditions"] if c["rule_id"] == "r5")
    assert (r5["status"], r5["reason"]) == ("unknown", "qualitative")
    assert r5["opinion"]["reason"] == "의견 1"
    saved = repo.saved[(10, 1, "r5")]
    assert saved["model"] == "small-model" and saved["opinion"]["company_fields"] == [
        "plan_info.item"
    ]


def test_tc_elg_08_status_is_deterministic_even_if_opinions_differ(api):
    repo = FakeRepo()
    results = []
    for _ in range(3):
        repo.saved.clear()  # 매번 새 의견 (내용이 달라짐)
        results.append(_post(api(repo, OpinionLLM())))
    statuses = [([c["status"] for c in r["conditions"]], r["overall"]) for r in results]
    assert statuses[0] == statuses[1] == statuses[2]


def test_tc_elg_09_cache_reused_until_company_changes(api):
    repo = FakeRepo()
    llm = OpinionLLM()
    client = api(repo, llm)
    _post(client)
    assert llm.calls == 1
    _post(client)
    assert llm.calls == 1  # 2회째 LLM 호출 0
    repo.companies[10]["updated_at"] = "2026-12-18T09:00:00+09:00"  # 표기만 다른 같은 시각
    _post(client)
    assert llm.calls == 1
    repo.companies[10]["updated_at"] = "2026-12-18T02:00:00+00:00"  # 기업 수정
    _post(client)
    assert llm.calls == 2


def test_cache_invalidated_by_new_analysis(api):
    repo = FakeRepo()
    llm = OpinionLLM()
    client = api(repo, llm)
    _post(client)
    _post(client)
    assert llm.calls == 1
    repo.analyses[1] = repo.analyses[1].model_copy(update={"analyzed_hash": "new-hash"})
    repo.announcements[1]["content_hash"] = "new-hash"
    _post(client)
    assert llm.calls == 2


def test_opinion_failure_keeps_judgement(api):
    repo = FakeRepo()
    body = _post(api(repo, OpinionLLM(fail=True)))
    assert "opinion_failed" in body["warnings"]
    assert body["overall"] == "unknown" and repo.writes == 0


def _many_qualitative(repo, n=6):
    root = repo.analyses[1].eligibility_rules.root
    extra = [
        r.model_copy(update={"id": f"q{i}", "text": f"정성 {i}"})
        for i, r in enumerate([root.items[-1]] * n)
    ]
    root.items.extend(extra)


def test_at_most_five_new_opinions_per_request(api):
    """NFR-ELG-04: 응답 안에서는 새 의견 5개만, 나머지는 응답 뒤 백그라운드로 (N4)."""
    repo = FakeRepo()
    _many_qualitative(repo)  # 정성 조건 7개 (r5 + q0~q5)
    llm = OpinionLLM()
    body = _post(api(repo, llm))
    with_opinion = [c for c in body["conditions"] if c.get("opinion")]
    assert len(with_opinion) == 5 and "opinion_partial" in body["warnings"]
    assert llm.calls == 7  # TestClient는 응답 뒤 백그라운드 작업까지 마친다
    again = _post(api(repo, llm))
    assert llm.calls == 7  # 두 번째는 전부 캐시
    assert "opinion_partial" not in again["warnings"]
    assert sum(1 for c in again["conditions"] if c.get("opinion")) == 7
    assert opinion_mod._IN_FLIGHT == {}  # 다 만들면 비움


def test_opinions_being_backfilled_are_not_made_twice(api):
    """백그라운드가 만드는 중인 의견은 그 사이 들어온 요청에서 다시 만들지 않는다."""
    repo = FakeRepo()
    _many_qualitative(repo)
    opinion_mod._IN_FLIGHT[(10, 1)] = {"q0", "q1", "q2"}
    try:
        llm = OpinionLLM()
        body = _post(api(repo, llm))
        made = {c["rule_id"] for c in body["conditions"] if c.get("opinion")}
        assert not made & {"q0", "q1", "q2"}
        assert "opinion_partial" in body["warnings"]
        assert llm.calls == 4  # 나머지 4개만 (r5, q3~q5)
    finally:
        opinion_mod._IN_FLIGHT.clear()
