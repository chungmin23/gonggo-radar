"""사업계획서 JSONB 형식 (DATA_MODEL 3-10, 6-9, 6-10, 6-11)의 단일 원본.

sections_def 의 섹션 정의는 분석 결과의 TemplateSection 을 그대로 쓴다 (지정·지침 양식과
기본 양식이 같은 형식).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from schemas.analysis_v1 import TemplateSection
from schemas.common import Schema

# ---- plan_info (company_profiles.plan_info) ----


class BudgetItem(Schema):
    item: str  # 예: 외주 개발비
    amount: int  # 원


class PlanInfo(BaseModel):
    """계획서용 기업 정보. 표준 키 외에 양식이 요구한 키(required_inputs.key)도 그대로 받는다."""

    model_config = ConfigDict(extra="allow")

    item_name: str | None = None  # 창업 아이템명
    item_summary: str | None = None
    target_customer: str | None = None
    problem: str | None = None
    solution: str | None = None
    business_model: str | None = None
    founder_name: str | None = None  # 블라인드 검사 대상
    founder_career: str | None = None
    team: str | None = None
    budget_total: int | None = None  # 원
    budget: list[BudgetItem] | None = None


SectionsDef = list[TemplateSection]

InputScope = Literal["profile", "plan"]  # profile = plan_info 표준 키, plan = 이 공고 전용 (inputs)


class MissingInput(Schema):
    """GET /v1/plans/prepare 의 missing_inputs (API_SPEC 9-1)."""

    key: str
    label: str
    section: str
    scope: InputScope


# ---- needs_info (6-10) ----


class NeedsInfo(Schema):
    section_key: str
    key: str
    label: str
    reason: str | None = None
    scope: InputScope


# ---- code_checks (6-11) ----


class UnknownNumber(Schema):
    text: str  # 계획서에 나온 표현 (예: 연 30% 성장)
    normalized: str  # 비교에 쓴 값 (예: 30%)


class CodeCheck(Schema):
    check: Literal["missing", "length", "budget_sum", "blind", "unknown_number"]
    ok: bool
    value: int | None = None
    limit: int | None = None
    expected: int | None = None
    found: list[str] = Field(default_factory=list)  # blind: 노출된 이름
    numbers: list[UnknownNumber] = Field(default_factory=list)  # unknown_number


# ---- evaluation (6-11) ----

RubricItem = Literal[
    "completeness", "specificity", "evidence", "consistency", "feasibility", "differentiation"
]


class OfficialGrade(Schema):
    criterion_id: str
    grade: int = Field(ge=0, le=5)
    points: float | None = None  # 코드 환산 (scoring.py)
    max: float | None = None
    quote: str
    reason: str


class RubricGrade(Schema):
    item: RubricItem
    grade: int = Field(ge=0, le=5)
    quote: str
    reason: str
    suggestion: str | None = None


class SectionScores(Schema):
    rubric_total: float
    rubric_max: float
    official_total: float | None = None  # 공식 배점 없으면 null
    official_max: float | None = None
