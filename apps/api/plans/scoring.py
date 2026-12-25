"""등급 → 배점 환산 (FR-PLN-05·06, TRD 5장 '계획서 점수').

LLM은 등급(0~5)과 인용만 낸다. 배점은 여기서만 계산한다: 등급 / 5 × 항목 배점.
루브릭 점수와 공식 점수는 합치지 않는다.
"""

from __future__ import annotations

from collections import Counter

from plans.code_check import ADVISORY_CHECKS
from plans.rubric import PASS_GRADE, RUBRIC_POINTS
from schemas.analysis_v1 import OfficialCriterionRef
from schemas.plans import CodeCheck, OfficialGrade, RubricGrade, SectionScores

MAX_GRADE = 5


def _points(grade: int, max_points: float) -> float:
    return round(grade / MAX_GRADE * max_points, 1)


def score_section(
    rubric: list[RubricGrade],
    official: list[OfficialGrade],
    criteria: list[OfficialCriterionRef],
) -> tuple[SectionScores, list[OfficialGrade]]:
    """루브릭 6항목은 각 1번씩 있어야 한다. 무효 평가는 호출 전에 걸러 '평가 실패'로 처리한다."""
    counts = Counter(g.item for g in rubric)
    if set(counts) != set(RUBRIC_POINTS) or any(n != 1 for n in counts.values()):
        raise ValueError(f"루브릭 항목이 6개 각 1번이 아님: {dict(counts)}")
    rubric_total = sum(_points(g.grade, RUBRIC_POINTS[g.item]) for g in rubric)

    max_by_id = {c.id: c.points for c in criteria}
    graded = [
        g.model_copy(
            update={
                "points": None
                if max_by_id.get(g.criterion_id) is None
                else _points(g.grade, max_by_id[g.criterion_id]),
                "max": max_by_id.get(g.criterion_id),
            }
        )
        for g in official
    ]
    with_points = [g for g in graded if g.points is not None]
    scores = SectionScores(
        rubric_total=rubric_total,
        rubric_max=sum(RUBRIC_POINTS.values()),
        official_total=sum(g.points for g in with_points) if with_points else None,
        official_max=sum(g.max for g in with_points) if with_points else None,
    )
    return scores, graded


def is_below_bar(rubric: list[RubricGrade], code_checks: list[CodeCheck]) -> bool:
    """미달 섹션: 루브릭 등급 3 미만 항목이 있거나 필수 코드 검증 실패 (TRD 4-6 decide).
    참고 검사(문체·정량 지표)는 실패해도 미달이 아니다."""
    return any(g.grade < PASS_GRADE for g in rubric) or any(
        not c.ok for c in code_checks if c.check not in ADVISORY_CHECKS
    )
