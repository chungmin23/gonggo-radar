"""Schema v0 — B owns; v1 is agreed by the team.

announcement_analysis JSONB 형식 (DATA_MODEL 3-6, 6-3, 6-5, 6-7)과
GET /v1/announcements/{id}/analysis 응답 (API_SPEC 6-3)의 단일 원본.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from schemas.common import Evidence, FieldStatus, FieldValue, Schema

# ---- 자격 조건 (DATA_MODEL 6-7) ----

RuleField = Literal[
    "business_age_years",
    "region",
    "annual_revenue",
    "employee_count",
    "founder_age",
    "industry",
    "business_status",
    "is_pre_founder",
    "company_size",  # 기업 규모 (COMPANY_SIZES 목록, in/not_in)
    "founder_region",  # 대표자 거주지 (region과 같은 값 형식)
    "custom",
]
RuleOp = Literal["eq", "neq", "lte", "gte", "between", "in", "not_in"]
RuleUnit = Literal["won", "person", "year"]
RuleKind = Literal["eligibility", "exclusion"]
GroupOp = Literal["AND", "OR"]
# 6-8의 정해진 키. 이 밖의 조건은 custom_key = null (answers에 저장)
CustomKey = Literal[
    "business_type",
    "tax_delinquent",
    "participation_restricted",
    "prior_support",
    "certifications",
    "founder_gender",
    "is_restart",
    "ip_count",
]
RuleValue = bool | int | float | str | list[str] | list[int | float]


class ReferenceDate(Schema):
    type: Literal["date", "notice_date", "deadline", "agreement_date", "not_found"]
    value: date | None = None  # type = date 일 때만
    evidence: list[Evidence] = Field(default_factory=list)


class Remediation(Schema):
    text: str
    deadline_type: Literal["date", "before_deadline", "before_agreement", "text"]
    deadline: date | None = None


class Rule(Schema):
    id: str  # 공고 안에서 유일 (예: r3). eligibility_opinions.rule_id
    kind: RuleKind
    field: RuleField
    op: RuleOp | None = None  # qualitative면 없음
    value: RuleValue | None = None  # unit으로 정규화한 값. between은 [min, max]
    unit: RuleUnit | None = None
    custom_key: CustomKey | None = None
    qualitative: bool = False  # true면 코드 비교 불가 → LLM 의견
    remediable: bool = False
    remediation: Remediation | None = None
    text: str  # 원문 요약 (화면 표시)
    evidence: list[Evidence] = Field(default_factory=list)


class RuleGroup(Schema):
    """root 아래 1단계 중첩 그룹."""

    id: str | None = None  # 판정 응답 groups[].id (예: g1). v0 추가 항목
    op: GroupOp
    rules: list[Rule]


class RootGroup(Schema):
    op: GroupOp
    items: list[Rule | RuleGroup]


class EligibilityRules(Schema):
    """못 찾으면 {"status": "not_found"} 만."""

    status: FieldStatus
    reference_date: ReferenceDate | None = None
    root: RootGroup | None = None


# ---- 기본 정보 ----


class BasicInfo(Schema):
    amount: str | None = None  # 지원 규모·금액 (원문 표현)
    support_content: str | None = None
    apply_method: str | None = None
    schedule: list[str] = Field(default_factory=list)  # 접수·평가·협약 일정 (원문 표현)


# ---- 우대 ----


class PreferenceItem(Schema):
    text: str
    points: float | None = None  # bonus_points일 때
    field: RuleField | None = None
    custom_key: CustomKey | None = None
    evidence: list[Evidence] = Field(default_factory=list)


class Preferences(FieldValue[list[PreferenceItem]]):
    type: Literal["bonus_points", "priority_rank"] | None = None


# ---- 평가 기준 ----


class CriterionItem(Schema):
    id: str  # sections_def.official_criteria[].id 와 같은 값 (예: c2)
    name: str
    points: float | None = None
    description: str | None = None


class EvaluationStage(Schema):
    name: str  # 예: 서류평가, 발표평가
    order: int
    method: str | None = None
    pass_rule: str | None = None  # 예: 고득점순 2배수
    items: list[CriterionItem] = Field(default_factory=list)


class EvaluationCriteriaValue(Schema):
    stages: list[EvaluationStage]


# ---- 양식 섹션 ----


class RequiredInput(Schema):
    key: str
    label: str
    scope: Literal["profile", "announcement"]


class BudgetRule(Schema):
    total_key: str
    items_required: bool = True


class OfficialCriterionRef(Schema):
    id: str
    name: str
    points: float | None = None


class TemplateSection(Schema):
    key: str  # 예: s3
    title: str
    guidance: str | None = None
    max_chars: int | None = None
    blind: bool = False
    budget: BudgetRule | None = None
    required_inputs: list[RequiredInput] = Field(default_factory=list)
    official_criteria: list[OfficialCriterionRef] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)


class TemplateVariant(Schema):
    name: str  # 예: 예비창업자용
    applies_when: str | None = None  # pre_founder / early_stage / all 등. null = 기본
    sections: list[TemplateSection]


class TemplateSections(Schema):
    status: FieldStatus
    variants: list[TemplateVariant] = Field(default_factory=list)
    required_inputs: list[RequiredInput] = Field(default_factory=list)  # 모든 variant 공통


# ---- 제출서류·경고·파일 ----


class RequiredDocument(Schema):
    name: str
    required: bool
    note: str | None = None


class AnalysisWarning(Schema):
    code: str  # file_conflict / file_failed / guideline_referenced / input_truncated / ...
    message: str
    file_ids: list[int] = Field(default_factory=list)


SegmentType = Literal[
    "notice",
    "application_form",
    "plan_template",
    "evaluation_table",
    "guideline",
    "faq",
    "pledge",
    "consent",
    "other",
]


class SegmentRef(Schema):
    file_id: int
    lines: tuple[int, int]


class FileSegment(Schema):
    lines: tuple[int, int]
    type: SegmentType
    variant: str | None = None
    duplicate_of: SegmentRef | None = None  # 같은 내용의 별도 서식 파일 구간 (대표)


class AnalysisFile(Schema):
    file_id: int
    name: str
    segments: list[FileSegment] = Field(default_factory=list)


TemplateSource = Literal["designated", "guideline", "default", "blocked"]
BlockedReason = Literal["parse_failed", "no_plan_required"]


class AnalysisContent(Schema):
    """JSONB 칸들 (DB 행과 API 응답이 공유)."""

    schema_version: Literal["v1"] = "v1"
    basic: FieldValue[BasicInfo] | None = None
    eligibility_rules: EligibilityRules
    preferences: Preferences | None = None
    evaluation_criteria: FieldValue[EvaluationCriteriaValue]
    template_sections: TemplateSections
    template_source: TemplateSource
    template_ref: str | None = None
    blocked_reason: BlockedReason | None = None
    required_documents: FieldValue[list[RequiredDocument]] | None = None
    warnings: list[AnalysisWarning] = Field(default_factory=list)


class AnnouncementAnalysisRow(AnalysisContent):
    """announcement_analysis 테이블 1행 (DATA_MODEL 3-6)."""

    id: int | None = None
    announcement_id: int
    source_file_ids: list[int]
    analyzed_hash: str
    models: dict[str, str]
    prompt_version: str
    job_id: int | None = None
    analyzed_at: datetime


class AnalysisResponse(AnalysisContent):
    """GET /v1/announcements/{id}/analysis 응답 (API_SPEC 6-3)."""

    announcement_id: int
    stale: bool
    analyzed_at: datetime
    files: list[AnalysisFile] = Field(default_factory=list)


# ---- 추출 LLM 출력 (Structured Output, API_SPEC 10-5) ----
# 저장 형식을 그대로 감싸고, 파일 사이 값이 다를 때 알리는 conflicts만 더한다 (FR-ANA-13).


class Conflict(Schema):
    message: str  # 예: 지원 금액이 공고문(5천만 원)과 지침(4천만 원)에서 다름. 공고문 값 사용
    file_ids: list[int]


class SegmentGuess(Schema):
    """애매한 구간 분류 (LLM_SMALL)."""

    type: SegmentType
    variant: str | None  # 양식이면 대상 (예: 예비창업자용). 없으면 null


class ExtractBasic(Schema):
    basic: FieldValue[BasicInfo]
    conflicts: list[Conflict]


class ExtractEligibility(Schema):
    eligibility_rules: EligibilityRules
    preferences: Preferences
    conflicts: list[Conflict]


class ExtractEvaluation(Schema):
    evaluation_criteria: FieldValue[EvaluationCriteriaValue]
    conflicts: list[Conflict]


class ExtractTemplate(Schema):
    template_sections: TemplateSections
    plan_required: bool  # 사업계획서를 제출받는 공고인지
    conflicts: list[Conflict]


class ExtractDocuments(Schema):
    required_documents: FieldValue[list[RequiredDocument]]
    conflicts: list[Conflict]


# ---- 분석 API 요청·응답 (API_SPEC 5-2, 6-1, 6-2) ----

JobStatus = Literal["queued", "running", "done", "failed"]
JobStep = Literal["download", "parse", "segment", "extract", "verify", "template", "store"]
JobErrorCode = Literal[
    "download_failed",
    "download_expired",
    "parse_failed_all",
    "cost_cap_reached",
    "server_restarted",
    "stalled",
    "internal",
]
ParseStatus = Literal["pending", "done", "failed", "skipped"]


class AnalysisRequest(Schema):
    force: bool = False  # "다시 분석". 결과가 오래됐거나 이전 작업이 실패했을 때만 허용


class AnalysisRequestResult(Schema):
    """200: 최신 결과 있음 / 202: 합류 또는 새 작업."""

    status: JobStatus
    announcement_id: int
    job_id: int | None = None
    step: JobStep | None = None
    joined: bool | None = None
    queue_position: int | None = None  # 새 작업일 때. 0 = 바로 실행


class JobFile(Schema):
    file_id: int
    name: str
    parse_status: ParseStatus
    parent_file_id: int | None = None  # ZIP 안쪽 파일


class AnalysisJob(Schema):
    job_id: int
    announcement_id: int
    status: JobStatus
    step: JobStep | None
    steps: list[JobStep]
    queue_position: int | None
    files: list[JobFile]
    error_code: JobErrorCode | None
    error: str | None
    detail_url: str | None = None  # failed일 때 원문 링크
    started_at: datetime | None


AnalysisStateValue = Literal["none", "queued", "running", "done", "stale", "failed", "unsupported"]


class AnalysisState(Schema):
    announcement_id: int
    analysis_target_id: int | None  # K-Startup이면 연결된 기업마당 공고 id
    state: AnalysisStateValue
    job_id: int | None = None
    step: JobStep | None = None
    error_code: JobErrorCode | None = None
    error: str | None = None
    analyzed_at: datetime | None = None
    eligibility_overall: Literal["met", "remediable", "unmet", "unknown"] | None = None
    quota: dict[str, int] | None = None  # P1 (하루 한도). MVP는 null
