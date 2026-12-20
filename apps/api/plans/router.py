"""계획서 API (API_SPEC 9-1~9-8, TRD 4-6 준비·생성 요청·결과 화면 이후).

자격 재계산(B의 eligibility 엔진)과 작업 큐는 의존성으로 받는다 (테스트는 교체).
작업은 공용 큐(analysis/queue.py의 plan_queue, 동시 1)로 실행.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from auth.deps import CurrentUser, CurrentUserDep
from plans.code_check import run_code_checks
from plans.export_docx import ExportData, ExportSection, build_docx
from plans.facts import build_facts
from plans.graph import run_plan_job, run_reevaluate_job, run_rewrite_job
from plans.prompts import PROMPT_VERSION
from plans.repo import PlanRepo, SupabasePlanRepo
from plans.runner import local_runner
from plans.templates import (
    BUDGET_ITEMS_INPUT,
    CUSTOM_BASE_INPUTS,
    ResolvedTemplate,
    build_sections,
    missing_inputs,
    required_inputs,
    resolve_template,
)
from schemas.analysis_v1 import AnnouncementAnalysisRow, BudgetRule, TemplateSection
from schemas.plans import (
    CodeCheck,
    MissingInput,
    NeedsInfo,
    PlanInfo,
    SectionDraft,
    SectionScores,
)
from shared.db import get_db
from shared.errors import ApiError
from shared.settings import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/plans", tags=["plans"])

TEMPLATE_LABELS = {"psst": "기본 양식 (PSST)"}
CUSTOM_LABEL = "직접 입력한 목차"
DECISION_ORDER = ("designated", "guideline", "default", "blocked")
BUSY = ("queued", "running")
ANALYZED_SOURCES = ("designated", "guideline")  # 공고에서 뽑은 목차 (고치면 sections_edited)

# ---- 의존성 (테스트·연결 시 교체) ----

# (분석, 기업) → {"overall": ..., "template_variant": 이름 | None}. 판정할 수 없으면 None
EligibilityJudge = Callable[
    [AnnouncementAnalysisRow, Mapping[str, Any]], Awaitable[Mapping[str, Any] | None]
]
# 큐에 넣을 작업 (계획서 동시 1). 생성·다시 평가·섹션 다시 쓰기가 같은 큐를 쓴다
PlanTask = Callable[[], Awaitable[None]]
# (plan_id, 작업) → 대기 순번
PlanEnqueuer = Callable[[int, PlanTask], Awaitable[int]]


def get_plan_repo() -> PlanRepo:
    return SupabasePlanRepo(get_db())


def get_eligibility_judge() -> EligibilityJudge:
    # B의 판정 엔진 (코드만, LLM 의견 없음): overall·template_variant
    from eligibility.service import SupabaseEligibilityRepo, plan_judge_factory

    return plan_judge_factory(SupabaseEligibilityRepo(get_db()))


def get_plan_enqueuer() -> PlanEnqueuer:
    # local_runner = 공용 큐의 plan_queue (plans/runner.py)
    return local_runner.enqueue


RepoDep = Annotated[PlanRepo, Depends(get_plan_repo)]
JudgeDep = Annotated[EligibilityJudge, Depends(get_eligibility_judge)]
EnqueueDep = Annotated[PlanEnqueuer, Depends(get_plan_enqueuer)]

# ---- 응답·요청 모델 ----


class TemplateOut(BaseModel):
    source: str
    ref: str | None
    label: str | None
    variant: str | None
    blocked_reason: str | None
    default_notice: bool
    detail_url: str | None  # 차단일 때만: 원문 링크


class DecisionStep(BaseModel):
    step: str
    result: str  # used / skipped / not_applicable


class SectionOut(BaseModel):
    key: str
    title: str
    # 목차 편집 화면용 (FR-PLN-27)
    guidance: str | None = None
    max_chars: int | None = None
    budget: bool = False
    blind: bool = False
    required_keys: list[str] = Field(default_factory=list)  # 이 섹션이 요구하는 입력 키


class CustomTemplateOut(BaseModel):
    """양식 선택지 (FR-PLN-01·13·27)."""

    allowed: bool  # 목차 직접 입력·편집 가능 (계획서를 받지 않는 공고만 불가)
    practice_allowed: bool  # 연습용 기본 양식 선택 가능 (양식을 못 찾은 공고만)
    choice_required: bool  # 기본 양식을 자동으로 쓰지 않음: 목차 입력이나 연습용 선택이 필요


class EligibilityOut(BaseModel):
    overall: str | None


class ExistingPlan(BaseModel):
    plan_id: int
    status: str
    stale: bool


class PrepareResponse(BaseModel):
    template: TemplateOut
    decision_steps: list[DecisionStep]
    sections: list[SectionOut]
    prefilled: dict[str, Any]
    missing_inputs: list[MissingInput]
    eligibility: EligibilityOut
    existing_plan: ExistingPlan | None
    custom: CustomTemplateOut
    # 목차를 고치거나 새로 만들 때 물을 수 있는 입력 중 비어 있는 것 (섹션 required_keys로 고름)
    input_catalog: list[MissingInput]
    # 기존 계획서가 입력·편집한 목차로 만들어졌으면 그 목차 (다시 생성 때 불러옴)
    saved_sections: list[SectionOut] | None = None


class CreatePlanRequest(BaseModel):
    # 모르는 키(user_id·owner_id 등)는 거부하지 않고 버린다 (TRD 5장)
    model_config = ConfigDict(extra="ignore")

    announcement_id: int
    company_id: int
    inputs: dict[str, Any] = Field(default_factory=dict)
    confirm_unmet: bool = False
    regenerate: bool = False
    # 목차 직접 입력·편집 (FR-PLN-27). 보내면 이 목차로 생성, 없으면 분석한 양식 그대로
    sections: list[SectionDraft] | None = Field(default=None, min_length=1, max_length=20)
    blind: bool = False  # sections를 보낼 때만: 계획서 전체 블라인드
    use_default_template: bool = False  # 양식이 없는 공고에서 연습용 기본 양식을 고름 (FR-PLN-13)


class CreatePlanResponse(BaseModel):
    plan_id: int
    status: str
    queue_position: int


# ---- 공통 ----


class _Context:
    def __init__(self, repo: PlanRepo, user: CurrentUser, announcement_id: int, company_id: int):
        self.announcement = repo.announcement(announcement_id)
        self.company = repo.company(user, company_id)
        analysis = repo.analysis(announcement_id)
        if analysis is None:
            raise ApiError(409, "ANALYSIS_REQUIRED", "공고 분석을 먼저 실행해 주세요.")
        self.analysis = analysis
        self.plan = repo.find_plan(user, company_id, announcement_id)

    @property
    def plan_info(self) -> dict[str, Any]:
        return self.company.get("plan_info") or {}


async def _judge(judge: EligibilityJudge, ctx: _Context) -> tuple[str | None, str | None]:
    result = await judge(ctx.analysis, ctx.company)
    if result is None:
        return None, None
    return result.get("overall"), result.get("template_variant")


def _decision_steps(source: str) -> list[DecisionStep]:
    steps = []
    for step in DECISION_ORDER:
        if step == source:
            result = "used"
        elif step == "blocked":
            result = "not_applicable"
        else:
            result = "skipped"
        steps.append(DecisionStep(step=step, result=result))
    return steps


def _label(repo: PlanRepo, t: ResolvedTemplate) -> str | None:
    if t.source == "default":
        return TEMPLATE_LABELS.get(t.ref or "")
    if t.ref and t.ref.isdigit():
        return repo.file_name(int(t.ref))
    return None


_INT_KEYS = {k for k, f in PlanInfo.model_fields.items() if f.annotation == int | None}


def _plan_info_values(profile: dict[str, Any]) -> dict[str, Any]:
    """표준 키 답(웹은 글자로 보냄)을 PlanInfo 형식으로 바꾼다. 예: "50,000,000" → 50000000.

    글자로 저장하면 budget_sum 검사 등이 그 값을 못 읽는다 (DATA_MODEL 6-9).
    """
    cleaned = {
        k: v.replace(",", "").strip() if k in _INT_KEYS and isinstance(v, str) else v
        for k, v in profile.items()
    }
    try:
        info = PlanInfo.model_validate(cleaned)
    except ValidationError as e:
        keys = sorted({str(err["loc"][0]) for err in e.errors() if err["loc"]})
        raise ApiError(422, "INVALID_REQUEST", "답의 형식이 맞지 않습니다.", {"keys": keys}) from e
    return info.model_dump(include=set(profile))


def _same_time(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a == b
    return datetime.fromisoformat(a) == datetime.fromisoformat(b)


def _section_out(s: TemplateSection) -> SectionOut:
    return SectionOut(
        key=s.key,
        title=s.title,
        guidance=s.guidance,
        max_chars=s.max_chars,
        budget=s.budget is not None,
        blind=s.blind,
        required_keys=[r.key for r in required_inputs(s)],
    )


def _plan_blocked(t: ResolvedTemplate) -> bool:
    """계획서를 받지 않는 공고만 완전히 막는다. 양식을 못 읽은 공고는 목차 입력으로 진행 가능."""
    return t.source == "blocked" and t.blocked_reason == "no_plan_required"


# 목차를 새로 만들 때 물을 수 있는 입력 (기본 질문 세트 + 사업비). 빈 것만 input_catalog에
_CATALOG_SECTION = TemplateSection(
    key="",
    title="",
    budget=BudgetRule(total_key="budget_total"),
    required_inputs=[*CUSTOM_BASE_INPUTS, BUDGET_ITEMS_INPUT],
)


def _is_stale(ctx: _Context) -> bool:
    plan = ctx.plan or {}
    return not _same_time(plan.get("company_updated_at"), ctx.company.get("updated_at")) or (
        plan.get("analyzed_hash") != ctx.analysis.analyzed_hash
    )


# ---- 엔드포인트 ----


@router.get("/prepare", response_model=PrepareResponse)
async def prepare(
    user: CurrentUserDep,
    repo: RepoDep,
    judge: JudgeDep,
    announcement_id: Annotated[int, Query()],
    company_id: Annotated[int, Query()],
) -> PrepareResponse:
    ctx = _Context(repo, user, announcement_id, company_id)
    overall, variant = await _judge(judge, ctx)
    t = resolve_template(ctx.analysis, variant)
    plan = ctx.plan or {}
    inputs = plan.get("inputs") or {}
    keys = {r.key for s in [*t.sections, _CATALOG_SECTION] for r in required_inputs(s)}
    filled = {**ctx.plan_info, **inputs}
    saved = None
    if plan.get("template_source") == "custom" or plan.get("sections_edited"):
        saved = [_section_out(TemplateSection.model_validate(s)) for s in plan["sections_def"]]

    return PrepareResponse(
        template=TemplateOut(
            source=t.source,
            ref=t.ref,
            label=_label(repo, t),
            variant=t.variant,
            blocked_reason=t.blocked_reason,
            default_notice=t.default_notice,
            detail_url=ctx.announcement.get("detail_url") if t.source == "blocked" else None,
        ),
        decision_steps=_decision_steps(t.source),
        sections=[_section_out(s) for s in t.sections],
        prefilled={k: filled[k] for k in sorted(keys) if filled.get(k) not in (None, "", [], {})},
        missing_inputs=missing_inputs(t.sections, ctx.plan_info, inputs),
        eligibility=EligibilityOut(overall=overall),
        existing_plan=(
            ExistingPlan(plan_id=ctx.plan["id"], status=ctx.plan["status"], stale=_is_stale(ctx))
            if ctx.plan
            else None
        ),
        custom=CustomTemplateOut(
            allowed=not _plan_blocked(t),
            practice_allowed=t.source == "default",
            choice_required=t.source in ("default", "blocked"),
        ),
        input_catalog=missing_inputs([*t.sections, _CATALOG_SECTION], ctx.plan_info, inputs),
        saved_sections=saved,
    )


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=CreatePlanResponse)
async def create_plan(
    body: CreatePlanRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    judge: JudgeDep,
    enqueue: EnqueueDep,
) -> CreatePlanResponse:
    ctx = _Context(repo, user, body.announcement_id, body.company_id)
    overall, variant = await _judge(judge, ctx)
    t = resolve_template(ctx.analysis, variant)
    blocked = ApiError(
        422,
        "TEMPLATE_BLOCKED",
        "이 공고는 계획서를 생성할 수 없습니다.",
        {"blocked_reason": t.blocked_reason},
    )
    # 양식 결정 (FR-PLN-01·13·27): 입력한 목차 > 공고 양식 > 직접 고른 연습용 기본 양식
    source, ref, variant_name, edited = t.source, t.ref, t.variant, False
    if body.sections is not None:
        if _plan_blocked(t):
            raise blocked
        analyzed = t.source in ANALYZED_SOURCES
        sections, edited = build_sections(t.sections if analyzed else [], body.sections, body.blind)
        if not analyzed:  # 양식이 없거나 못 읽은 공고: 사용자가 만든 목차
            source, ref, variant_name, edited = "custom", None, None, False
    elif t.source == "blocked":
        raise blocked
    elif t.source == "default" and not body.use_default_template:
        raise ApiError(
            422,
            "TEMPLATE_REQUIRED",
            "공고에서 계획서 양식을 찾지 못했습니다. "
            "목차를 입력하거나 연습용 기본 양식을 골라 주세요.",
        )
    else:
        sections = t.sections
    # 다시 생성: 기존 계획서의 공고 전용 답은 준비 화면이 다시 묻지 않으므로 합쳐서 쓴다
    inputs = {**((ctx.plan or {}).get("inputs") or {}), **body.inputs}
    missing = missing_inputs(sections, ctx.plan_info, inputs)
    if missing:
        raise ApiError(
            400, "INPUTS_MISSING", "필수 입력이 비어 있습니다.", {"keys": [m.key for m in missing]}
        )
    if overall == "unmet" and not body.confirm_unmet:
        raise ApiError(
            409,
            "ELIGIBILITY_UNMET",
            "자격을 충족하지 못하는 공고입니다. 확인 후 다시 요청해 주세요.",
        )
    if ctx.plan and not body.regenerate:
        raise ApiError(409, "PLAN_EXISTS", "이미 이 기업·공고로 만든 계획서가 있습니다.")
    if ctx.plan and ctx.plan["status"] in BUSY:
        raise ApiError(409, "PLAN_BUSY", "계획서를 생성하는 중입니다.")

    settings = get_settings()
    row: dict[str, Any] = {
        "template_source": source,
        "template_ref": ref,
        "variant": variant_name,
        "sections_def": [s.model_dump(mode="json") for s in sections],
        "sections_edited": edited,
        "inputs": inputs,
        "status": "queued",
        "step": None,
        "iteration": 0,
        "needs_info": [],
        "eligibility_overall": overall,
        "company_updated_at": ctx.company["updated_at"],
        "analyzed_hash": ctx.analysis.analyzed_hash,
        "models": {"generate": settings.LLM_MAIN, "evaluate": settings.LLM_EVAL},
        "prompt_version": PROMPT_VERSION,
        "warnings": ["default_template"] if source == "default" else [],
        "error_code": None,
        "error": None,
        "heartbeat_at": None,
        "started_at": None,
        "finished_at": None,
    }
    if ctx.plan:
        plan_id = ctx.plan["id"]
        repo.reset_plan(plan_id, row)
    else:
        plan_id = repo.create_plan(
            {
                **row,
                "owner_id": str(user.id),
                "company_id": body.company_id,
                "announcement_id": body.announcement_id,
            }
        )
    position = await enqueue(plan_id, lambda: run_plan_job(plan_id))
    return CreatePlanResponse(plan_id=plan_id, status="queued", queue_position=position)


# ---- 결과 화면 (API_SPEC 9-3~9-8) ----


class VersionSummary(BaseModel):
    version: int
    source: str
    text: str
    scores: SectionScores | None
    code_checks: list[CodeCheck] | None


class PlanSectionOut(BaseModel):
    key: str
    title: str
    adopted: VersionSummary | None
    candidate: VersionSummary | None  # 채택되지 않은 최신 개선 버전


class RubricTotals(BaseModel):
    before: float | None  # 채택 버전 기준 섹션 평균
    after: float | None  # 후보가 있는 섹션은 후보로 바꿔 계산


class OfficialTotals(BaseModel):
    total: float | None
    max: float | None
    available: bool  # false = 공식 배점 없음 (루브릭과 합치지 않는다)


class Totals(BaseModel):
    rubric: RubricTotals
    official: OfficialTotals


class PlanTemplateOut(BaseModel):
    source: str  # designated / guideline / default / custom
    variant: str | None
    default_notice: bool
    edited: bool = False  # 공고 목차를 사용자가 고침 → '공고 양식과 다를 수 있음' (FR-PLN-27)


class PlanDetail(BaseModel):
    plan_id: int
    announcement_id: int
    company_id: int
    status: str
    step: str | None
    iteration: int
    template: PlanTemplateOut
    stale: bool
    sections: list[PlanSectionOut]
    totals: Totals
    preferences: list[dict[str, Any]]  # FR-PLN-12 (P2)
    needs_info: list[NeedsInfo]
    warnings: list[str]
    error_code: str | None


class VersionOut(BaseModel):
    version: int
    source: str
    adopted: bool
    parent_version: int | None
    text: str
    scores: SectionScores | None
    evaluation: dict[str, Any] | None
    code_checks: list[CodeCheck] | None
    created_at: str | None


class VersionsResponse(BaseModel):
    items: list[VersionOut]


class AdoptRequest(BaseModel):
    version: int


class AdoptResponse(BaseModel):
    adopted_version: int


class EditRequest(BaseModel):
    text: str


class EditResponse(BaseModel):
    version: int
    source: str
    adopted: bool
    evaluated: bool
    code_checks: list[CodeCheck]


class ReevaluateRequest(BaseModel):
    section_keys: list[str] | None = None  # 생략 시 미평가·편집된 채택 버전 전부


class RewriteRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    inputs: dict[str, Any] = Field(default_factory=dict)  # 공고 전용 답 → 이 계획서 inputs
    profile: dict[str, Any] = Field(default_factory=dict)  # 표준 키 답 → 기업 plan_info (내 기업만)


class JobAccepted(BaseModel):
    plan_id: int
    status: str
    step: str | None


PlanIdPath = Annotated[int, Path()]
SectionKeyPath = Annotated[str, Path()]


def _sections_def(plan: Mapping[str, Any]) -> list[TemplateSection]:
    return [TemplateSection.model_validate(s) for s in plan["sections_def"]]


def _section_or_404(plan: Mapping[str, Any], key: str) -> TemplateSection:
    section = next((s for s in _sections_def(plan) if s.key == key), None)
    if section is None:
        raise ApiError(404, "NOT_FOUND", "섹션을 찾을 수 없습니다.")
    return section


def _not_busy(plan: Mapping[str, Any]) -> None:
    if plan["status"] in BUSY:
        raise ApiError(409, "PLAN_BUSY", "계획서를 생성·평가하는 중입니다.")


def _require_adopted(repo: PlanRepo, plan_id: int, keys: list[str]) -> None:
    """다시 평가·다시 쓰기는 채택 버전이 있어야 한다 (생성에 실패한 섹션은 다시 생성으로)."""
    adopted = {r["section_key"] for r in repo.versions(plan_id) if r["adopted"]}
    missing = [k for k in keys if k not in adopted]
    if missing:
        raise ApiError(
            409, "CONFLICT", "아직 작성된 버전이 없는 섹션입니다.", {"section_keys": missing}
        )


def _summary(row: Mapping[str, Any] | None) -> VersionSummary | None:
    if row is None:
        return None
    return VersionSummary(
        version=row["version"],
        source=row["source"],
        text=row["text"],
        scores=row.get("scores"),
        code_checks=row.get("code_checks"),
    )


def _rubric(row: Mapping[str, Any] | None) -> float | None:
    return ((row or {}).get("scores") or {}).get("rubric_total")


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 1) if values else None


@router.get("/{plan_id}", response_model=PlanDetail)
async def get_plan(plan_id: PlanIdPath, user: CurrentUserDep, repo: RepoDep) -> PlanDetail:
    plan = repo.plan(user, plan_id)
    rows = repo.versions(plan_id)
    sections: list[PlanSectionOut] = []
    before: list[float] = []
    after: list[float] = []
    official_total = official_max = 0.0
    for s in _sections_def(plan):
        mine = [r for r in rows if r["section_key"] == s.key]
        adopted = next((r for r in mine if r["adopted"]), None)
        floor = adopted["version"] if adopted else 0
        newer = [
            r
            for r in mine
            if r["source"] == "improved" and not r["adopted"] and r["version"] > floor
        ]
        candidate = max(newer, key=lambda r: r["version"]) if newer else None
        sections.append(
            PlanSectionOut(
                key=s.key, title=s.title, adopted=_summary(adopted), candidate=_summary(candidate)
            )
        )
        if (b := _rubric(adopted)) is not None:
            before.append(b)
        if (a := _rubric(candidate) if _rubric(candidate) is not None else b) is not None:
            after.append(a)
        scores = (adopted or {}).get("scores") or {}
        if scores.get("official_max") is not None:
            official_total += scores.get("official_total") or 0
            official_max += scores["official_max"]

    company_updated_at, analyzed_hash = repo.freshness(plan["company_id"], plan["announcement_id"])
    stale = not _same_time(plan["company_updated_at"], company_updated_at) or (
        plan["analyzed_hash"] != analyzed_hash
    )
    available = official_max > 0
    return PlanDetail(
        plan_id=plan_id,
        announcement_id=plan["announcement_id"],
        company_id=plan["company_id"],
        status=plan["status"],
        step=plan.get("step"),
        iteration=plan["iteration"],
        template=PlanTemplateOut(
            source=plan["template_source"],
            variant=plan.get("variant"),
            default_notice=plan["template_source"] == "default",
            edited=bool(plan.get("sections_edited")),
        ),
        stale=stale,
        sections=sections,
        totals=Totals(
            rubric=RubricTotals(before=_avg(before), after=_avg(after)),
            official=OfficialTotals(
                total=official_total if available else None,
                max=official_max if available else None,
                available=available,
            ),
        ),
        preferences=[],
        needs_info=plan.get("needs_info") or [],
        warnings=plan.get("warnings") or [],
        error_code=plan.get("error_code"),
    )


@router.get("/{plan_id}/sections/{key}/versions", response_model=VersionsResponse)
async def list_versions(
    plan_id: PlanIdPath, key: SectionKeyPath, user: CurrentUserDep, repo: RepoDep
) -> VersionsResponse:
    plan = repo.plan(user, plan_id)
    _section_or_404(plan, key)
    rows = sorted(repo.versions(plan_id, key), key=lambda r: r["version"])
    return VersionsResponse(
        items=[
            VersionOut(
                version=r["version"],
                source=r["source"],
                adopted=r["adopted"],
                parent_version=r.get("parent_version"),
                text=r["text"],
                scores=r.get("scores"),
                evaluation=r.get("evaluation"),
                code_checks=r.get("code_checks"),
                created_at=r.get("created_at"),
            )
            for r in rows
        ]
    )


@router.post("/{plan_id}/sections/{key}/adopt", response_model=AdoptResponse)
async def adopt_version(
    plan_id: PlanIdPath,
    key: SectionKeyPath,
    body: AdoptRequest,
    user: CurrentUserDep,
    repo: RepoDep,
) -> AdoptResponse:
    """채택 / 유지 (FR-PLN-10, TC-PLN-10). 섹션당 채택 1개."""
    plan = repo.plan(user, plan_id)
    _section_or_404(plan, key)
    _not_busy(plan)
    if all(r["version"] != body.version for r in repo.versions(plan_id, key)):
        raise ApiError(404, "NOT_FOUND", "버전을 찾을 수 없습니다.")
    repo.adopt(plan_id, key, body.version)
    return AdoptResponse(adopted_version=body.version)


@router.patch("/{plan_id}/sections/{key}", response_model=EditResponse)
async def edit_section(
    plan_id: PlanIdPath,
    key: SectionKeyPath,
    body: EditRequest,
    user: CurrentUserDep,
    repo: RepoDep,
) -> EditResponse:
    """직접 편집 → 새 user_edit 버전(채택, 미평가). 코드 검증만 바로 실행 (FR-PLN-11)."""
    plan = repo.plan(user, plan_id)
    section = _section_or_404(plan, key)
    _not_busy(plan)
    if section.max_chars is not None and len(body.text) > section.max_chars * 2:
        raise ApiError(
            400, "INVALID_REQUEST", f"본문이 너무 깁니다 (최대 {section.max_chars * 2}자)."
        )
    job = repo.job(plan_id)
    facts = build_facts(
        company=job.company,
        plan_info=job.plan_info,
        inputs=job.inputs,
        announcement=job.announcement,
    )
    checks = run_code_checks(section, body.text, facts)
    rows = repo.versions(plan_id, key)
    adopted = next((r for r in rows if r["adopted"]), None)
    version = max((r["version"] for r in rows), default=0) + 1
    repo.add_version(
        plan_id,
        {
            "section_key": key,
            "version": version,
            "source": "user_edit",
            "parent_version": adopted["version"] if adopted else None,
            "iteration": plan["iteration"],
            "text": body.text,
            "char_count": len(body.text),
            "code_checks": [c.model_dump() for c in checks],
            "adopted": False,
        },
    )
    repo.adopt(plan_id, key, version)
    return EditResponse(
        version=version, source="user_edit", adopted=True, evaluated=False, code_checks=checks
    )


@router.post(
    "/{plan_id}/reevaluate", status_code=status.HTTP_202_ACCEPTED, response_model=JobAccepted
)
async def reevaluate(
    plan_id: PlanIdPath,
    user: CurrentUserDep,
    repo: RepoDep,
    enqueue: EnqueueDep,
    body: ReevaluateRequest | None = None,
) -> JobAccepted:
    """채택 버전에 코드 검증 + 평가 (캐시 적용, FR-PLN-11, TC-PLN-11)."""
    plan = repo.plan(user, plan_id)
    _not_busy(plan)
    if body is not None and body.section_keys is not None:
        keys = body.section_keys
        for key in keys:
            _section_or_404(plan, key)
        _require_adopted(repo, plan_id, keys)
    else:
        keys = [
            r["section_key"]
            for r in repo.versions(plan_id)
            if r["adopted"] and r.get("evaluation") is None
        ]
    if not keys:  # 다시 평가할 섹션이 없다
        return JobAccepted(plan_id=plan_id, status=plan["status"], step=plan.get("step"))
    repo.update_plan(plan_id, {"status": "running", "step": "evaluate"})
    await enqueue(plan_id, lambda: run_reevaluate_job(plan_id, keys))
    return JobAccepted(plan_id=plan_id, status="running", step="evaluate")


@router.post(
    "/{plan_id}/sections/{key}/rewrite",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobAccepted,
)
async def rewrite_section(
    plan_id: PlanIdPath,
    key: SectionKeyPath,
    body: RewriteRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    enqueue: EnqueueDep,
) -> JobAccepted:
    """추가 정보 답을 반영해 그 섹션만 개선 → 검증 → 평가 1회 (FR-PLN-09). 결과는 새 후보."""
    plan = repo.plan(user, plan_id)
    _section_or_404(plan, key)
    _not_busy(plan)
    _require_adopted(repo, plan_id, [key])
    inputs = {**(plan.get("inputs") or {}), **body.inputs}
    profile = _plan_info_values(body.profile)
    fields: dict[str, Any] = {"status": "running", "step": "improve"}
    if profile:
        # 표준 키 답은 기업 정보에 저장해 다른 공고에서 다시 묻지 않는다 (FR-PLN-19).
        # 저장하면 기업 updated_at이 바뀌므로, 원래 최신이던 계획서는 최신으로 유지한다
        company_updated_at, _ = repo.freshness(plan["company_id"], plan["announcement_id"])
        was_fresh = _same_time(plan["company_updated_at"], company_updated_at)
        saved_at = repo.save_plan_info(user, plan["company_id"], profile)
        if saved_at is None:  # 샘플 기업: 기업 정보는 고치지 않고 이 계획서의 답으로만 쓴다
            inputs = {**inputs, **profile}
        elif was_fresh:
            fields["company_updated_at"] = saved_at
    repo.update_plan(plan_id, {**fields, "inputs": inputs})
    await enqueue(plan_id, lambda: run_rewrite_job(plan_id, key))
    return JobAccepted(plan_id=plan_id, status="running", step="improve")


DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
KST = timezone(timedelta(hours=9))


def _template_label(repo: PlanRepo, plan: Mapping[str, Any]) -> str:
    ref = plan.get("template_ref") or ""
    if plan["template_source"] == "default":
        return TEMPLATE_LABELS.get(ref, "기본 양식")
    if plan["template_source"] == "custom":
        return CUSTOM_LABEL
    name = repo.file_name(int(ref)) if ref.isdigit() else None
    edited = "목차 수정" if plan.get("sections_edited") else None
    return " · ".join(p for p in (name or "공고 지정 양식", plan.get("variant"), edited) if p)


@router.get(
    "/{plan_id}/export.docx",
    response_class=Response,
    responses={200: {"content": {DOCX_MEDIA_TYPE: {}}}},
)
async def export_docx(plan_id: PlanIdPath, user: CurrentUserDep, repo: RepoDep) -> Response:
    """채택 버전만으로 DOCX를 만들어 바로 돌려준다 (FR-PLN-24, TC-PLN-15). 저장하지 않는다."""
    plan = repo.plan(user, plan_id)
    _not_busy(plan)
    job = repo.job(plan_id)
    adopted = {r["section_key"]: r for r in repo.versions(plan_id) if r["adopted"]}
    budget = [
        (b["item"], int(b["amount"]))
        for b in job.plan_info.get("budget") or []
        if isinstance(b, Mapping) and "item" in b and "amount" in b
    ]
    today = datetime.now(KST).date()
    data = ExportData(
        announcement_title=job.announcement.get("title") or "",
        company_name=job.company.get("name") or "",
        template_label=_template_label(repo, plan),
        default_template=plan["template_source"] == "default",
        created_on=today,
        sections=[
            ExportSection(
                title=s.title,
                text=(adopted.get(s.key) or {}).get("text"),
                budget=budget if s.budget and budget else None,
            )
            for s in _sections_def(plan)
        ],
    )
    filename = f"사업계획서_{data.company_name}_{plan['announcement_id']}_{today:%Y%m%d}.docx"
    return Response(
        content=build_docx(data),
        media_type=DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="plan-{plan_id}.docx"; '
            f"filename*=UTF-8''{quote(filename)}"
        },
    )
