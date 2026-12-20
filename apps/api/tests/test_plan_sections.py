"""계획서 결과 화면 API (API_SPEC 9-3~9-8, FR-PLN-09~11·17, TC-PLN-10·11)."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from auth.deps import CurrentUser, get_current_user
from main import app
from plans.repo import PlanJob
from plans.router import get_plan_enqueuer, get_plan_repo
from schemas.analysis_v1 import OfficialCriterionRef, TemplateSection
from shared.errors import not_found

ME = CurrentUser(id=uuid4(), is_anonymous=True)
SECTIONS = [
    TemplateSection(
        key="s1",
        title="문제 인식",
        max_chars=20,
        official_criteria=[OfficialCriterionRef(id="c1", name="문제 인식", points=25)],
    ),
    TemplateSection(key="s2", title="실현 가능성"),
]
UPDATED = "2026-12-17T01:00:00+00:00"


def _scores(rubric, official=None, official_max=None):
    return {
        "rubric_total": rubric,
        "rubric_max": 100,
        "official_total": official,
        "official_max": official_max,
    }


def _row(key, version, source, adopted, text="본문", scores=None, evaluation=None):
    return {
        "section_key": key,
        "version": version,
        "source": source,
        "adopted": adopted,
        "parent_version": version - 1 if version > 1 else None,
        "text": text,
        "scores": scores,
        "evaluation": evaluation if evaluation is not None else ({} if scores else None),
        "code_checks": [],
        "created_at": "2026-12-17T02:00:00+00:00",
    }


class FakeRepo:
    def __init__(self, status="done", rows=None):
        self._plan = {
            "id": 57,
            "owner_id": str(ME.id),
            "company_id": 7,
            "announcement_id": 128244,
            "status": status,
            "step": "finalize",
            "iteration": 1,
            "template_source": "designated",
            "variant": "예비창업자용",
            "sections_def": [s.model_dump() for s in SECTIONS],
            "inputs": {"a": 1},
            "needs_info": [],
            "warnings": [],
            "error_code": None,
            "company_updated_at": UPDATED,
            "analyzed_hash": "h1",
        }
        self.rows = rows if rows is not None else []
        self.updates: list[dict] = []
        self.fresh = (UPDATED, "h1")

    def plan(self, _user, plan_id):
        if plan_id != 57:
            raise not_found()
        return self._plan

    def versions(self, plan_id, section_key=None):
        return [r for r in self.rows if section_key in (None, r["section_key"])]

    def adopt(self, plan_id, section_key, version):
        for r in self.rows:
            if r["section_key"] == section_key:
                r["adopted"] = r["version"] == version

    def add_version(self, plan_id, row):
        self.rows.append({"scores": None, "evaluation": None, "created_at": None, **row})

    def update_plan(self, plan_id, fields):
        self.updates.append(fields)

    def freshness(self, company_id, announcement_id):
        return self.fresh

    def job(self, plan_id):
        return PlanJob(
            plan_id=57,
            sections=SECTIONS,
            models={},
            company={"name": "에이랩"},
            plan_info={},
            inputs={},
            announcement={},
            prompt_version="plan-v1",
        )


@pytest.fixture
def setup():
    tasks: list[tuple[int, object]] = []

    async def enqueue(plan_id, task):
        tasks.append((plan_id, task))
        return 0

    def _setup(repo: FakeRepo) -> tuple[TestClient, list]:
        app.dependency_overrides[get_current_user] = lambda: ME
        app.dependency_overrides[get_plan_repo] = lambda: repo
        app.dependency_overrides[get_plan_enqueuer] = lambda: enqueue
        return TestClient(app), tasks

    yield _setup
    app.dependency_overrides.clear()


def _rows():
    return [
        _row("s1", 1, "generated", True, scores=_scores(60, 15, 25)),
        _row("s1", 2, "improved", False, scores=_scores(80, 20, 25)),
        _row("s2", 1, "generated", True, scores=_scores(70)),
    ]


# ---- 9-3 계획서 ----


def test_get_plan_shows_adopted_candidate_and_totals(setup):
    client, _ = setup(FakeRepo(rows=_rows()))
    body = client.get("/v1/plans/57").json()
    s1, s2 = body["sections"]
    assert (s1["adopted"]["version"], s1["candidate"]["version"]) == (1, 2)
    assert s2["candidate"] is None
    assert body["totals"]["rubric"] == {"before": 65.0, "after": 75.0}
    assert body["totals"]["official"] == {"total": 15.0, "max": 25.0, "available": True}
    assert body["stale"] is False and body["template"]["default_notice"] is False
    assert (body["announcement_id"], body["company_id"]) == (128244, 7)


def test_get_plan_without_official_points_is_unavailable(setup):
    rows = [_row("s2", 1, "generated", True, scores=_scores(70))]
    client, _ = setup(FakeRepo(rows=rows))
    official = client.get("/v1/plans/57").json()["totals"]["official"]
    assert official == {"total": None, "max": None, "available": False}


def test_get_plan_stale_when_company_changed(setup):
    repo = FakeRepo(rows=_rows())
    repo.fresh = ("2026-12-18T00:00:00+00:00", "h1")
    client, _ = setup(repo)
    assert client.get("/v1/plans/57").json()["stale"] is True


def test_other_users_plan_is_404(setup):
    client, _ = setup(FakeRepo(rows=_rows()))
    assert client.get("/v1/plans/58").status_code == 404
    assert client.get("/v1/plans/57/sections/s9/versions").status_code == 404


# ---- 9-4·9-5 버전·채택 ----


def test_versions_list_in_order(setup):
    client, _ = setup(FakeRepo(rows=_rows()))
    items = client.get("/v1/plans/57/sections/s1/versions").json()["items"]
    assert [(i["version"], i["adopted"]) for i in items] == [(1, True), (2, False)]


def test_adopt_changes_adopted_version_tc_pln_10(setup):
    repo = FakeRepo(rows=_rows())
    client, _ = setup(repo)
    r = client.post("/v1/plans/57/sections/s1/adopt", json={"version": 2})
    assert r.json() == {"adopted_version": 2}
    assert [r["adopted"] for r in repo.versions(57, "s1")] == [False, True]
    # 유지(v1 다시 채택)
    client.post("/v1/plans/57/sections/s1/adopt", json={"version": 1})
    assert [r["adopted"] for r in repo.versions(57, "s1")] == [True, False]


def test_adopt_unknown_version_404_and_busy_409(setup):
    client, _ = setup(FakeRepo(rows=_rows()))
    assert client.post("/v1/plans/57/sections/s1/adopt", json={"version": 9}).status_code == 404
    client, _ = setup(FakeRepo(status="running", rows=_rows()))
    r = client.post("/v1/plans/57/sections/s1/adopt", json={"version": 2})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "PLAN_BUSY")


# ---- 9-6·9-7 편집·다시 평가 ----


def test_edit_creates_adopted_unevaluated_version_tc_pln_11(setup):
    repo = FakeRepo(rows=_rows())
    client, _ = setup(repo)
    r = client.patch("/v1/plans/57/sections/s1", json={"text": "에이랩은 고객 120곳"})
    body = r.json()
    assert (body["version"], body["source"], body["adopted"], body["evaluated"]) == (
        3,
        "user_edit",
        True,
        False,
    )
    checks = {c["check"]: c["ok"] for c in body["code_checks"]}
    assert checks["unknown_number"] is False
    v3 = repo.versions(57, "s1")[-1]
    assert (v3["parent_version"], v3["iteration"], v3["evaluation"]) == (1, 1, None)
    assert [r["adopted"] for r in repo.versions(57, "s1")] == [False, False, True]


def test_edit_longer_than_twice_limit_is_400(setup):
    client, _ = setup(FakeRepo(rows=_rows()))
    r = client.patch("/v1/plans/57/sections/s1", json={"text": "가" * 41})
    assert r.status_code == 400


def test_reevaluate_defaults_to_unevaluated_adopted_sections(setup):
    rows = [*_rows(), _row("s2", 2, "user_edit", True)]
    rows[2]["adopted"] = False
    repo = FakeRepo(rows=rows)
    client, tasks = setup(repo)
    r = client.post("/v1/plans/57/reevaluate")
    assert r.status_code == 202
    assert r.json() == {"plan_id": 57, "status": "running", "step": "evaluate"}
    assert repo.updates == [{"status": "running", "step": "evaluate"}]
    assert len(tasks) == 1 and tasks[0][0] == 57


def test_reevaluate_nothing_to_do(setup):
    client, tasks = setup(FakeRepo(rows=_rows()))
    r = client.post("/v1/plans/57/reevaluate", json={})
    assert r.json()["status"] == "done" and tasks == []


def test_reevaluate_busy_409(setup):
    client, _ = setup(FakeRepo(status="queued", rows=_rows()))
    assert client.post("/v1/plans/57/reevaluate").status_code == 409


# ---- 9-8 섹션 다시 쓰기 ----


def test_rewrite_saves_answers_and_queues(setup):
    repo = FakeRepo(rows=_rows())
    client, tasks = setup(repo)
    r = client.post(
        "/v1/plans/57/sections/s2/rewrite", json={"inputs": {"hiring_plan_in_term": "2명"}}
    )
    assert r.status_code == 202 and r.json()["step"] == "improve"
    assert repo.updates[0]["inputs"] == {"a": 1, "hiring_plan_in_term": "2명"}
    assert len(tasks) == 1


# ---- 9-9 DOCX ----


def test_export_docx_tc_pln_15(setup):
    import io
    from urllib.parse import unquote

    from docx import Document

    repo = FakeRepo(rows=_rows())
    repo.file_name = lambda _id: "서식모음.hwpx"
    repo._plan["template_ref"] = "5122"
    client, _ = setup(repo)
    r = client.get("/v1/plans/57/export.docx")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    disposition = unquote(r.headers["content-disposition"])
    assert "사업계획서_에이랩_128244_" in disposition
    doc = Document(io.BytesIO(r.content))
    texts = [p.text for p in doc.paragraphs]
    assert "양식: 서식모음.hwpx · 예비창업자용" in texts


def test_export_docx_busy_and_not_found(setup):
    client, _ = setup(FakeRepo(status="running", rows=_rows()))
    r = client.get("/v1/plans/57/export.docx")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "PLAN_BUSY")
    assert client.get("/v1/plans/58/export.docx").status_code == 404


def test_cors_exposes_docx_filename(setup):
    """웹(다른 출처)이 한글 파일 이름을 읽을 수 있어야 한다 (API_SPEC 9-9)."""
    client, _ = setup(FakeRepo(rows=_rows()))
    r = client.get("/v1/plans/57/export.docx", headers={"Origin": "http://localhost:3000"})
    assert "content-disposition" in r.headers["access-control-expose-headers"].lower()


# ---- 채택 버전이 없는 섹션 ----


def test_rewrite_and_reevaluate_need_adopted_version(setup):
    rows = [_row("s1", 1, "generated", True, scores=_scores(60, 15, 25))]  # s2는 생성 실패
    client, tasks = setup(FakeRepo(rows=rows))
    r = client.post("/v1/plans/57/sections/s2/rewrite", json={"inputs": {}})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "CONFLICT")
    r = client.post("/v1/plans/57/reevaluate", json={"section_keys": ["s2"]})
    assert r.status_code == 409 and tasks == []


# ---- 다시 쓰기의 표준 키 답 (FR-PLN-19) ----


def test_rewrite_profile_answers_keep_fresh_plan_fresh(setup):
    repo = FakeRepo(rows=_rows())
    saved: list = []
    repo.save_plan_info = lambda _u, cid, answers: (
        saved.append((cid, answers)) or "2026-12-18T00:00:00+00:00"
    )
    client, _ = setup(repo)
    r = client.post(
        "/v1/plans/57/sections/s2/rewrite",
        json={"inputs": {"hiring": "2명"}, "profile": {"founder_career": "10년"}},
    )
    assert r.status_code == 202
    assert saved == [(7, {"founder_career": "10년"})]
    update = repo.updates[0]
    assert update["company_updated_at"] == "2026-12-18T00:00:00+00:00"  # 원래 최신 → 최신 유지
    assert update["inputs"] == {"a": 1, "hiring": "2명"}


def test_rewrite_profile_answers_are_saved_as_plan_info_types(setup):
    """웹은 답을 글자로 보낸다. budget_total(원, int)은 숫자로 저장해야 예산 합계 검사가 돈다."""
    repo = FakeRepo(rows=_rows())
    saved: list = []
    repo.save_plan_info = lambda _u, _cid, answers: saved.append(answers) or None
    client, _ = setup(repo)
    r = client.post(
        "/v1/plans/57/sections/s2/rewrite",
        json={"profile": {"budget_total": "50,000,000", "founder_career": "10년"}},
    )
    assert r.status_code == 202
    assert saved == [{"budget_total": 50_000_000, "founder_career": "10년"}]


def test_rewrite_profile_answer_with_wrong_type_is_rejected(setup):
    repo = FakeRepo(rows=_rows())
    client, _ = setup(repo)
    r = client.post(
        "/v1/plans/57/sections/s2/rewrite", json={"profile": {"budget_total": "오천만 원"}}
    )
    assert r.status_code == 422
    assert repo.updates == []


def test_rewrite_profile_answers_on_stale_plan_stay_stale(setup):
    repo = FakeRepo(rows=_rows())
    repo.fresh = ("2026-12-17T05:00:00+00:00", "h1")  # 이미 기업 정보가 바뀐 계획서
    repo.save_plan_info = lambda *_: "2026-12-18T00:00:00+00:00"
    client, _ = setup(repo)
    client.post("/v1/plans/57/sections/s2/rewrite", json={"profile": {"founder_career": "10년"}})
    assert "company_updated_at" not in repo.updates[0]


def test_rewrite_profile_answers_for_sample_company_go_to_plan_inputs(setup):
    repo = FakeRepo(rows=_rows())
    repo.save_plan_info = lambda *_: None  # 샘플 기업
    client, _ = setup(repo)
    client.post("/v1/plans/57/sections/s2/rewrite", json={"profile": {"founder_career": "10년"}})
    assert repo.updates[0]["inputs"] == {"a": 1, "founder_career": "10년"}


def test_get_plan_marks_edited_and_custom_template(setup):
    """공고 목차를 고친 계획서는 edited, 직접 입력한 목차는 source = custom (FR-PLN-27)."""
    repo = FakeRepo(rows=_rows())
    repo._plan["sections_edited"] = True
    client, _ = setup(repo)
    assert client.get("/v1/plans/57").json()["template"]["edited"] is True
    repo._plan.update(template_source="custom", variant=None, sections_edited=False)
    t = client.get("/v1/plans/57").json()["template"]
    assert (t["source"], t["edited"], t["default_notice"]) == ("custom", False, False)


def test_template_label_for_custom_and_edited():
    from plans.router import _template_label

    class Files:
        def file_name(self, _id):
            return "서식.hwpx"

    plan = {"template_source": "custom", "template_ref": None}
    assert _template_label(Files(), plan) == "직접 입력한 목차"
    plan = {
        "template_source": "designated",
        "template_ref": "5",
        "variant": "예비창업자용",
        "sections_edited": True,
    }
    assert _template_label(Files(), plan) == "서식.hwpx · 예비창업자용 · 목차 수정"
