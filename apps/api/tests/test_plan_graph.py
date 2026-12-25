"""계획서 LangGraph 흐름 (FR-PLN-03·08·09·16·17, TC-PLN-04·07·08)."""

from plans.graph import run_plan, run_reevaluate, run_rewrite
from plans.repo import PlanJob
from schemas.analysis_v1 import BudgetRule, OfficialCriterionRef, TemplateSection
from tests.plan_fakes import FakeLLM, current_section, evaluation, write

GOOD = "본 기업은 동네 마트 점주를 위한 재고관리 앱을 만든다."
WEAK = "본 기업은 앱을 만든다."
BETTER = "본 기업은 바코드 촬영으로 입출고를 기록하는 앱을 만든다."
SECTIONS = [
    TemplateSection(
        key="s1",
        title="문제 인식",
        max_chars=500,
        official_criteria=[OfficialCriterionRef(id="c1", name="문제 인식", points=25)],
    ),
    TemplateSection(key="s2", title="실현 가능성", max_chars=500),
]


class FakeStore:
    def __init__(self, sections=SECTIONS, cache=None):
        self.job = PlanJob(
            plan_id=57,
            sections=list(sections),
            models={"generate": "gen-model", "evaluate": "eval-model"},
            company={"name": "에이랩", "employee_count": 3},
            plan_info={"budget_total": 50_000_000},
            inputs={},
            announcement={"title": "AI 초기창업"},
            prompt_version="plan-v1",
        )
        self.steps: list[tuple[str, int]] = []
        self.versions: dict[tuple[str, int], dict] = {}
        self.cache = cache or {}
        self.finished = None
        self.failed = None

    def load(self, plan_id):
        assert plan_id == 57
        return self.job

    def set_step(self, plan_id, step, iteration):
        self.steps.append((step, iteration))

    def add_version(self, plan_id, row):
        self.versions[(row["section_key"], row["version"])] = dict(row)

    def update_version(self, plan_id, section_key, version, fields):
        self.versions[(section_key, version)].update(fields)

    def cached_evaluation(self, plan_id, cache_key):
        return self.cache.get(cache_key)

    def section_rows(self, plan_id, section_key):
        rows = [v for (k, _), v in self.versions.items() if k == section_key]
        return sorted(rows, key=lambda r: r["version"])

    def finish(self, plan_id, needs_info):
        self.finished = needs_info

    def fail(self, plan_id, error_code, error):
        self.failed = (error_code, error)


def _eval_for(texts_to_grades):
    """본문에 따라 등급을 다르게 주는 평가 응답."""

    def respond(messages):
        body = messages[1]["content"].split("## 섹션 본문\n", 1)[1]
        for text, grades in texts_to_grades.items():
            if body == text:
                return evaluation(text, grades, official=[("c1", 3)])
        raise AssertionError(f"모르는 본문: {body}")

    return respond


async def test_all_sections_pass_no_improvement():
    llm = FakeLLM(default={"plan_generate": write(GOOD), "plan_evaluate": _eval_for({GOOD: {}})})
    store = FakeStore()
    await run_plan(57, store=store, llm=llm)

    assert store.failed is None and store.finished == []
    assert [s for s, _ in store.steps] == ["load", "generate", "code_check", "evaluate", "finalize"]
    v1 = store.versions[("s1", 1)]
    assert (v1["source"], v1["adopted"], v1["iteration"]) == ("generated", True, 0)
    assert v1["scores"]["official_total"] == 15 and v1["code_checks"] and v1["eval_cache_key"]
    assert llm.count("plan_improve") == 0
    gen = llm.calls[0]
    assert gen["model"] == "gen-model" and "허용 사실" in gen["messages"][1]["content"]
    assert all(c["model"] == "eval-model" for c in llm.calls if c["purpose"] == "plan_evaluate")


async def test_only_below_bar_sections_are_improved_and_not_adopted():
    def gen(messages):
        return write(WEAK if "실현 가능성" in current_section(messages) else GOOD)

    llm = FakeLLM(
        default={
            "plan_generate": gen,
            "plan_improve": write(BETTER),
            "plan_evaluate": _eval_for({GOOD: {}, WEAK: {"specificity": 1}, BETTER: {}}),
        }
    )
    store = FakeStore()
    await run_plan(57, store=store, llm=llm)

    assert llm.count("plan_improve") == 1
    v2 = store.versions[("s2", 2)]
    assert (v2["source"], v2["adopted"], v2["parent_version"], v2["iteration"]) == (
        "improved",
        False,
        1,
        1,
    )
    assert store.versions[("s2", 1)]["adopted"] is True
    assert ("s1", 2) not in store.versions
    assert ("improve", 1) in store.steps


async def test_stops_when_score_does_not_improve_tc_pln_07():
    llm = FakeLLM(
        default={
            "plan_generate": write(WEAK),
            "plan_improve": write(BETTER),
            "plan_evaluate": _eval_for({WEAK: {"specificity": 1}, BETTER: {"specificity": 1}}),
        }
    )
    store = FakeStore(sections=[SECTIONS[1]])
    await run_plan(57, store=store, llm=llm)
    assert llm.count("plan_improve") == 1  # 1회차 후 점수 변화 없음 → 2회차 없음
    assert store.finished is not None


async def test_improves_at_most_twice():
    texts = iter(["개선 1회차 본문이다.", "개선 2회차 본문이다.", "개선 3회차 본문이다."])
    grades = {WEAK: 1, "개선 1회차 본문이다.": 2, "개선 2회차 본문이다.": 2}

    def evaluate(messages):
        body = messages[1]["content"].split("## 섹션 본문\n", 1)[1]
        # 회차마다 등급 합이 오르도록: 다른 항목을 올려 준다
        extra = {"evidence": 5} if body.startswith("개선 2") else {}
        return evaluation(body, {"specificity": grades[body], **extra})

    llm = FakeLLM(
        default={
            "plan_generate": write(WEAK),
            "plan_improve": lambda _m: write(next(texts)),
            "plan_evaluate": evaluate,
        }
    )
    store = FakeStore(sections=[SECTIONS[1]])
    await run_plan(57, store=store, llm=llm)
    assert llm.count("plan_improve") == 2
    assert max(v for _, v in store.versions) == 3


async def test_unknown_number_left_after_improvement_becomes_needs_info_tc_pln_04():
    fake_text = "본 기업은 연 매출 30억을 달성했다."
    llm = FakeLLM(
        default={
            "plan_generate": write(fake_text),
            "plan_improve": write(fake_text),
            "plan_evaluate": _eval_for({fake_text: {}}),
        }
    )
    store = FakeStore(sections=[SECTIONS[1]])
    await run_plan(57, store=store, llm=llm)

    v1 = store.versions[("s2", 1)]
    assert any(c["check"] == "unknown_number" and not c["ok"] for c in v1["code_checks"])
    assert llm.count("plan_improve") >= 1
    keys = [n["key"] for n in store.finished]
    assert "number_evidence" in keys


async def test_same_text_uses_eval_cache_tc_pln_08():
    first = FakeLLM(default={"plan_generate": write(GOOD), "plan_evaluate": _eval_for({GOOD: {}})})
    store = FakeStore(sections=[SECTIONS[1]])
    await run_plan(57, store=store, llm=first)
    v = store.versions[("s2", 1)]
    cache = {v["eval_cache_key"]: {"evaluation": v["evaluation"], "scores": v["scores"]}}

    second = FakeLLM(default={"plan_generate": write(GOOD)})
    store2 = FakeStore(sections=[SECTIONS[1]], cache=cache)
    await run_plan(57, store=store2, llm=second)
    assert second.count("plan_evaluate") == 0
    assert store2.versions[("s2", 1)]["scores"] == v["scores"]


async def test_generation_needs_info_is_collected():
    from schemas.plans import NeedsInfoOut

    ask = NeedsInfoOut(key="target_market_size", label="목표 시장 규모", reason="시장 규모 필요")
    llm = FakeLLM(
        default={"plan_generate": write(GOOD, [ask]), "plan_evaluate": _eval_for({GOOD: {}})}
    )
    store = FakeStore(sections=[SECTIONS[1]])
    await run_plan(57, store=store, llm=llm)
    assert store.finished == [
        {
            "section_key": "s2",
            "key": "target_market_size",
            "label": "목표 시장 규모",
            "reason": "시장 규모 필요",
            "scope": "plan",
        }
    ]


async def test_improved_section_keeps_only_latest_version_questions():
    """개선한 섹션은 마지막 버전의 질문만 남긴다. 회차마다 비슷한 질문이 key만 바뀌어 쌓이던 문제
    (eval plan-v4-style: 계획서 1건 32~89개). 개선하지 않은 섹션의 질문은 그대로 둔다."""
    from schemas.plans import NeedsInfoOut

    def ask(key):
        return NeedsInfoOut(key=key, label=key, reason="근거 필요")

    texts = iter(["첫 번째 개선 본문이다.", "두 번째 개선 본문이다."])
    asks = iter([[ask("interview_findings")], [ask("interview_method")]])

    def gen(messages):
        if "실현 가능성" in current_section(messages):
            return write(WEAK, [ask("interview_details")])
        return write(GOOD, [ask("market_size")])

    def evaluate(messages):
        body = messages[1]["content"].split("## 섹션 본문\n", 1)[1]
        if body == GOOD:
            return evaluation(body, {})
        # 회차마다 점수가 올라 2회까지 개선
        grades = {WEAK: {"specificity": 1}, "첫 번째 개선 본문이다.": {"specificity": 2}}
        return evaluation(body, grades.get(body, {"specificity": 2, "evidence": 5}))

    llm = FakeLLM(
        default={
            "plan_generate": gen,
            "plan_improve": lambda _m: write(next(texts), next(asks)),
            "plan_evaluate": evaluate,
        }
    )
    store = FakeStore()
    await run_plan(57, store=store, llm=llm)

    assert llm.count("plan_improve") == 2
    assert sorted((n["section_key"], n["key"]) for n in store.finished) == [
        ("s1", "market_size"),  # 개선하지 않은 섹션: 처음 질문 유지
        ("s2", "interview_method"),  # 개선한 섹션: 마지막 버전 질문만
    ]


async def test_budget_section_fails_check_and_is_improved_tc_pln_05():
    section = TemplateSection(key="s3", title="사업비", budget=BudgetRule(total_key="budget_total"))
    bad = "| 항목 | 금액 |\n|---|---|\n| 개발 | 4,800만 원 |\n| 합계 | 4,800만 원 |"
    good = "| 항목 | 금액 |\n|---|---|\n| 개발 | 5,000만 원 |\n| 합계 | 5,000만 원 |"
    llm = FakeLLM(
        default={
            "plan_generate": write(bad),
            "plan_improve": write(good),
            "plan_evaluate": lambda m: evaluation("| 개발 |"),
        }
    )
    store = FakeStore(sections=[section])
    await run_plan(57, store=store, llm=llm)
    assert llm.count("plan_improve") == 1
    budget = {c["check"]: c for c in store.versions[("s3", 2)]["code_checks"]}["budget_sum"]
    assert budget["ok"]


async def test_all_sections_failing_marks_plan_failed():
    llm = FakeLLM(default={"plan_generate": RuntimeError("boom")})
    store = FakeStore()
    await run_plan(57, store=store, llm=llm)
    assert store.failed[0] == "internal" and store.finished is None


async def test_one_section_failure_keeps_other_sections():
    """섹션 하나가 실패해도 다른 섹션은 저장되고 계획서는 완료된다 (TRD 2-7)."""

    def gen(messages):
        if "실현 가능성" in current_section(messages):
            raise RuntimeError("timeout")
        return write(GOOD)

    llm = FakeLLM(default={"plan_generate": gen, "plan_evaluate": _eval_for({GOOD: {}})})
    store = FakeStore()
    await run_plan(57, store=store, llm=llm)
    assert store.failed is None and store.finished == []
    assert ("s1", 1) in store.versions and ("s2", 1) not in store.versions


async def test_evaluation_failure_leaves_section_unevaluated():
    llm = FakeLLM(default={"plan_generate": write(GOOD), "plan_evaluate": RuntimeError("boom")})
    store = FakeStore(sections=[SECTIONS[1]])
    await run_plan(57, store=store, llm=llm)
    assert store.failed is None
    v1 = store.versions[("s2", 1)]
    assert v1["code_checks"] and "scores" not in v1  # 미평가 → 다시 평가 가능


# ---- 다시 평가·섹션 다시 쓰기 (API_SPEC 9-7·9-8, TC-PLN-11) ----


def _edited_store(text: str) -> FakeStore:
    store = FakeStore(sections=[SECTIONS[1]])
    store.job = store.job.__class__(
        **{
            **store.job.__dict__,
            "iteration": 1,
            "needs_info": [
                {
                    "section_key": "s2",
                    "key": "hiring_plan_in_term",
                    "label": "채용 계획",
                    "reason": None,
                    "scope": "plan",
                },
                {
                    "section_key": "s1",
                    "key": "founder_career",
                    "label": "경력",
                    "reason": None,
                    "scope": "profile",
                },
            ],
        }
    )
    store.add_version(
        57,
        {"section_key": "s2", "version": 1, "source": "generated", "text": WEAK, "adopted": False},
    )
    store.add_version(
        57,
        {"section_key": "s2", "version": 2, "source": "user_edit", "text": text, "adopted": True},
    )
    return store


async def test_reevaluate_scores_adopted_version_without_new_version():
    store = _edited_store(GOOD)
    llm = FakeLLM(default={"plan_evaluate": _eval_for({GOOD: {}})})
    await run_reevaluate(57, ["s2"], store=store, llm=llm)

    assert store.failed is None and llm.count("plan_evaluate") == 1
    v2 = store.versions[("s2", 2)]
    assert v2["scores"]["rubric_total"] == 80 and v2["code_checks"]
    assert ("s2", 3) not in store.versions
    assert len(store.finished) == 2  # 기존 질문 유지


async def test_rewrite_makes_unadopted_candidate_and_refreshes_section_questions():
    store = _edited_store(WEAK)
    llm = FakeLLM(default={"plan_improve": write(BETTER), "plan_evaluate": _eval_for({BETTER: {}})})
    await run_rewrite(57, "s2", store=store, llm=llm)

    v3 = store.versions[("s2", 3)]
    assert (v3["source"], v3["adopted"], v3["parent_version"], v3["iteration"]) == (
        "improved",
        False,
        2,
        1,
    )
    assert store.versions[("s2", 2)]["adopted"] is True
    assert WEAK in llm.calls[0]["messages"][1]["content"]  # 채택 버전을 고친다
    assert [n["key"] for n in store.finished] == ["founder_career"]  # s2 질문은 답해서 사라짐
