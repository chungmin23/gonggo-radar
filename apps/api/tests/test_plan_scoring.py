"""등급 → 배점 환산 (FR-PLN-05·06, DATA_MODEL 6-11). 점수는 코드가 결정한다."""

import pytest

from plans.rubric import RUBRIC_POINTS, load_examples
from plans.scoring import is_below_bar, score_section
from schemas.analysis_v1 import OfficialCriterionRef
from schemas.plans import CodeCheck, OfficialGrade, RubricGrade


def _rubric(grades: dict[str, int]) -> list[RubricGrade]:
    return [RubricGrade(item=k, grade=g, quote="q", reason="r") for k, g in grades.items()]


ALL_FOUR = dict.fromkeys(RUBRIC_POINTS, 4)


def test_rubric_points_sum_to_100():
    assert sum(RUBRIC_POINTS.values()) == 100


def test_score_section_converts_grades_by_weight():
    grades = {**ALL_FOUR, "specificity": 2, "differentiation": 5}
    scores, official = score_section(_rubric(grades), [], [])
    # 20·4/5 ×2 + 20·2/5 + 15·4/5 ×2 + 10·5/5 = 32 + 8 + 24 + 10
    assert (scores.rubric_total, scores.rubric_max) == (74, 100)
    assert scores.official_total is None and official == []


def test_official_points_from_criterion_max():
    criteria = [OfficialCriterionRef(id="c2", name="실현 가능성", points=30)]
    graded = [OfficialGrade(criterion_id="c2", grade=3, quote="q", reason="r")]
    scores, official = score_section(_rubric(ALL_FOUR), graded, criteria)
    assert (official[0].points, official[0].max) == (18, 30)
    assert (scores.official_total, scores.official_max) == (18, 30)


def test_no_official_points_means_unavailable():
    """배점 없는 기준은 '공식 배점 없음' — 점수를 만들지 않는다."""
    criteria = [OfficialCriterionRef(id="c1", name="문제 인식", points=None)]
    graded = [OfficialGrade(criterion_id="c1", grade=3, quote="q", reason="r")]
    scores, official = score_section(_rubric(ALL_FOUR), graded, criteria)
    assert scores.official_total is None and official[0].points is None


def test_rubric_must_cover_each_item_once():
    with pytest.raises(ValueError):
        score_section(_rubric({"completeness": 3}), [], [])


def test_below_bar_when_any_grade_under_3_or_check_failed():
    ok_checks = [CodeCheck(check="missing", ok=True)]
    assert not is_below_bar(_rubric(dict.fromkeys(RUBRIC_POINTS, 3)), ok_checks)
    assert is_below_bar(_rubric({**ALL_FOUR, "evidence": 2}), ok_checks)
    assert is_below_bar(_rubric(ALL_FOUR), [CodeCheck(check="blind", ok=False)])


def test_advisory_check_failure_is_not_below_bar_fr_pln_04():
    """문체·정량 지표는 참고 검사: 실패해도 개선 루프를 돌리지 않는다 (숫자 지어내기 압박 방지)."""
    advisory = [CodeCheck(check="style_structure", ok=False), CodeCheck(check="kpi", ok=False)]
    assert not is_below_bar(_rubric(ALL_FOUR), advisory)
    # 필수 검사 실패는 그대로 미달
    assert is_below_bar(_rubric(ALL_FOUR), [*advisory, CodeCheck(check="budget_sum", ok=False)])


def test_rubric_examples_cover_items_at_three_levels():
    examples = load_examples()
    assert len(examples) == 18
    assert {(e.item, e.grade) for e in examples} == {
        (item, g) for item in RUBRIC_POINTS for g in (1, 3, 5)
    }
