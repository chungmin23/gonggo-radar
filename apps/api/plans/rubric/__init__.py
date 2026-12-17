"""공통 루브릭 6항목: 기준 문장·배점·고정 예시 18개 (FR-PLN-06, DATA_MODEL 6-11).

평가 프롬프트에 그대로 넣는다. 기준 문장·예시를 고치면 평가 프롬프트 버전도 함께 올린다.
"""

import json
from functools import cache
from pathlib import Path

from schemas.common import Schema
from schemas.plans import RubricItem

RUBRIC_POINTS: dict[RubricItem, int] = {
    "completeness": 20,
    "specificity": 20,
    "evidence": 20,
    "consistency": 15,
    "feasibility": 15,
    "differentiation": 10,
}

RUBRIC_LABELS: dict[RubricItem, str] = {
    "completeness": "완전성",
    "specificity": "구체성",
    "evidence": "근거성",
    "consistency": "일관성",
    "feasibility": "실현 가능성",
    "differentiation": "차별성",
}

# 등급 0~5. 5 = 심사위원이 더 물을 것이 없음, 3 = 기본은 갖췄으나 보완 필요, 0 = 해당 내용 없음
RUBRIC_CRITERIA: dict[RubricItem, str] = {
    "completeness": "섹션 지침이 요구한 항목을 빠짐없이 다루는가",
    "specificity": "대상·수량·기간·방법이 일반론이 아니라 이 사업에 맞게 구체적인가",
    "evidence": "주장마다 출처·자료·실적 같은 근거가 붙어 있는가",
    "consistency": "섹션 안의 내용과 숫자가 서로, 그리고 다른 정보와 어긋나지 않는가",
    "feasibility": "일정·인력·예산으로 계획을 실제로 해낼 수 있어 보이는가",
    "differentiation": "기존 대안과 무엇이 다른지 비교해 분명히 밝히는가",
}

PASS_GRADE = 3  # 이 등급 미만 항목이 있으면 개선 대상 (TRD 4-6 decide)


class RubricExample(Schema):
    item: RubricItem
    grade: int
    text: str  # 계획서 문장 예시
    reason: str  # 이 등급인 이유


@cache
def load_examples() -> tuple[RubricExample, ...]:
    raw = json.loads((Path(__file__).parent / "examples.json").read_text(encoding="utf-8"))
    return tuple(RubricExample.model_validate(e) for e in raw)
