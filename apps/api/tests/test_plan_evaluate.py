"""섹션 평가: 인용 확인·재평가·캐시 키 (FR-PLN-05~07, TC-PLN-06·08, NFR-PLN-03·04)."""

from plans.evaluate import eval_cache_key, evaluate_section
from schemas.analysis_v1 import OfficialCriterionRef, TemplateSection
from tests.plan_fakes import FakeLLM, evaluation

TEXT = "본 기업은 동네 마트 점주를 위한 재고관리 앱을 만든다. 바코드 촬영으로 입출고를 기록한다."
QUOTE = "바코드 촬영으로 입출고를 기록한다"
SECTION = TemplateSection(
    key="s2",
    title="실현 가능성",
    guidance="해결 방법",
    official_criteria=[OfficialCriterionRef(id="c2", name="실현 가능성", points=30)],
)


async def test_valid_evaluation_is_scored_by_code():
    llm = FakeLLM({"plan_evaluate": [evaluation(QUOTE, {"evidence": 2}, official=[("c2", 3)])]})
    ev, scores = await evaluate_section(llm, "eval-model", SECTION, TEXT)
    assert ev.invalid == []
    assert scores is not None and scores.official_total == 18 and scores.rubric_total == 72
    call = llm.calls[0]
    assert call["model"] == "eval-model" and call["kw"]["temperature"] == 0


async def test_evaluation_gets_only_text_and_criteria():
    """NFR-PLN-03: 생성 프롬프트·허용 사실 없이 본문과 기준만."""
    llm = FakeLLM({"plan_evaluate": [evaluation(QUOTE, official=[("c2", 3)])]})
    await evaluate_section(llm, "m", SECTION, TEXT)
    prompt = "\n".join(m["content"] for m in llm.calls[0]["messages"])
    assert TEXT in prompt and "허용 사실" not in prompt


async def test_invalid_quote_reevaluated_once_tc_pln_06():
    bad = evaluation("본문에 없는 문장", official=[("c2", 3)])
    good = evaluation(QUOTE, official=[("c2", 3)])
    llm = FakeLLM({"plan_evaluate": [bad, good]})
    ev, scores = await evaluate_section(llm, "m", SECTION, TEXT)
    assert llm.count("plan_evaluate") == 2
    assert ev.invalid == [] and scores is not None


async def test_still_invalid_after_retry_is_evaluation_failure_tc_pln_06():
    bad = evaluation("본문에 없는 문장", official=[("c2", 3)])
    llm = FakeLLM({"plan_evaluate": [bad, bad]})
    ev, scores = await evaluate_section(llm, "m", SECTION, TEXT)
    assert llm.count("plan_evaluate") == 2
    assert "completeness" in ev.invalid and "c2" in ev.invalid
    assert scores is None  # 평가 실패: 점수를 만들지 않는다


async def test_out_of_range_grade_is_invalid():
    llm = FakeLLM({"plan_evaluate": [evaluation(QUOTE, {"evidence": 7})] * 2})
    ev, scores = await evaluate_section(
        llm, "m", SECTION.model_copy(update={"official_criteria": []}), TEXT
    )
    assert ev.invalid == ["evidence"] and scores is None


async def test_no_official_points_skips_official():
    section = SECTION.model_copy(
        update={"official_criteria": [OfficialCriterionRef(id="c2", name="x", points=None)]}
    )
    llm = FakeLLM({"plan_evaluate": [evaluation(QUOTE, official=[("c2", 3)])]})
    ev, scores = await evaluate_section(llm, "m", section, TEXT)
    assert ev.official == [] and scores.official_total is None
    assert "(없음" in llm.calls[0]["messages"][1]["content"]


def test_cache_key_same_text_same_key_tc_pln_08():
    assert eval_cache_key(SECTION, TEXT, "m") == eval_cache_key(SECTION, TEXT, "m")
    assert eval_cache_key(SECTION, TEXT, "m") != eval_cache_key(SECTION, TEXT + ".", "m")
    assert eval_cache_key(SECTION, TEXT, "m") != eval_cache_key(SECTION, TEXT, "other")
