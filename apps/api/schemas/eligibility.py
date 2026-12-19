"""Schema v0 — B owns; v1 is agreed by the team.

POST /v1/eligibility 요청·응답 (API_SPEC 8-1). 미리보기(8-2)도 같은 응답 형식.
"""

from datetime import date
from typing import Any, Literal

from pydantic import Field

from schemas.analysis_v1 import CustomKey, GroupOp, RuleField, RuleKind
from schemas.common import Evidence, Schema

EligibilityStatus = Literal["met", "remediable", "unmet", "unknown"]
UnknownReason = Literal["missing_info", "ambiguous", "qualitative"]


class EligibilityRequest(Schema):
    announcement_id: int
    company_id: int


class ReferenceDateOut(Schema):
    value: date | None
    source: Literal["date", "notice_date", "deadline", "today"]
    label: str


class RemediationPlan(Schema):
    value: Any
    by: date | None = None


class ConditionRemediation(Schema):
    text: str
    plan: RemediationPlan | None = None  # 기업의 planned_changes에서 찾은 보완 계획
    deadline_unclear: bool = False


class Question(Schema):
    target: Literal["column", "extra_fields", "planned_changes", "answers"]  # 답 저장 위치
    key: str
    label: str
    input: Literal["boolean", "number", "text", "date", "select"]
    options: list[str] | None = None  # input = select 일 때


class Opinion(Schema):
    """정성 조건 LLM 의견. 표시용이며 status를 바꾸지 않는다."""

    leaning: Literal["likely_met", "likely_unmet", "unclear"]
    reason: str


class OpinionOut(Schema):
    """정성 조건 의견 LLM 출력 (API_SPEC 10-7, Structured Output)."""

    leaning: Literal["likely_met", "likely_unmet", "unclear"]
    reason: str  # 기업 정보의 어떤 점 때문에 그렇게 보는지 (2문장 이내)
    company_fields: list[str]  # 근거로 쓴 기업 정보 항목 이름


class Condition(Schema):
    rule_id: str
    group: str | None = None
    kind: RuleKind
    text: str
    field: RuleField
    custom_key: CustomKey | None = None
    company_value: Any = None
    status: EligibilityStatus
    reason: UnknownReason | None = None  # status = unknown 일 때
    evidence: list[Evidence] = Field(default_factory=list)
    remediation: ConditionRemediation | None = None
    question: Question | None = None  # reason = missing_info
    opinion: Opinion | None = None  # reason = qualitative


class GroupResult(Schema):
    id: str
    op: GroupOp
    rule_ids: list[str]
    status: EligibilityStatus


class QuestionItem(Question):
    rule_id: str


class PreferenceResult(Schema):
    text: str
    applies: bool | None  # null = 모름. 자격에는 영향 없음


class TemplateVariantRef(Schema):
    name: str
    applies_when: str | None = None


class EligibilityResponse(Schema):
    announcement_id: int
    company_id: int | None  # 미리보기(8-2)는 저장 전이라 null
    reference_date: ReferenceDateOut
    overall: EligibilityStatus
    conditions: list[Condition]
    groups: list[GroupResult] = Field(default_factory=list)
    questions: list[QuestionItem] = Field(default_factory=list)
    preferences: list[PreferenceResult] = Field(default_factory=list)
    template_variant: TemplateVariantRef | None = None
    stale_analysis: bool = False
    # opinion_failed / opinion_partial(새 의견 5개 초과분은 다음 요청에)
    # / opinion_after_save(미리보기)
    warnings: list[str] = Field(default_factory=list)
