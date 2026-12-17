"""계획서 준비·생성 요청 (API_SPEC 9-1·9-2, TRD 4-6 준비·생성 요청).

자격 재계산(B의 eligibility 엔진)과 작업 큐(analysis/queue.py)는 아직 없어 의존성으로 받는다.
연결 전 기본값: 판정 없음(overall = null), 큐 대기 상태로만 저장.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from auth.deps import CurrentUser, CurrentUserDep
from plans.prompts import PROMPT_VERSION
from plans.repo import PlanRepo, SupabasePlanRepo
from plans.templates import ResolvedTemplate, missing_inputs, required_inputs, resolve_template
from schemas.analysis_v1 import AnnouncementAnalysisRow
from schemas.plans import MissingInput
from shared.db import get_db
from shared.errors import ApiError
from shared.settings import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/plans", tags=["plans"])

TEMPLATE_LABELS = {"psst": "기본 양식 (PSST)"}
DECISION_ORDER = ("designated", "guideline", "default", "blocked")
BUSY = ("queued", "running")

# ---- 의존성 (테스트·연결 시 교체) ----

# (분석, 기업) → {"overall": ..., "template_variant": 이름 | None}. 판정할 수 없으면 None
EligibilityJudge = Callable[
    [AnnouncementAnalysisRow, Mapping[str, Any]], Awaitable[Mapping[str, Any] | None]
]
# plan_id → 대기 순번
PlanEnqueuer = Callable[[int], Awaitable[int]]


def get_plan_repo() -> PlanRepo:
    return SupabasePlanRepo(get_db())


async def _no_judge(_analysis: AnnouncementAnalysisRow, _company: Mapping[str, Any]) -> None:
    # TODO(B): eligibility 엔진이 생기면 overall·template_variant를 돌려주도록 연결
    return None


def get_eligibility_judge() -> EligibilityJudge:
    return _no_judge


async def _no_queue(plan_id: int) -> int:
    # TODO(B): analysis/queue.py(계획서 동시 1)에 넣고 plans.graph.run_plan_job(plan_id)로 실행
    logger.warning("계획서 큐 미연결: plan_id=%s 는 queued 상태로 남음", plan_id)
    return 0


def get_plan_enqueuer() -> PlanEnqueuer:
    return _no_queue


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


class CreatePlanRequest(BaseModel):
    # 모르는 키(user_id·owner_id 등)는 거부하지 않고 버린다 (TRD 5장)
    model_config = ConfigDict(extra="ignore")

    announcement_id: int
    company_id: int
    inputs: dict[str, Any] = Field(default_factory=dict)
    confirm_unmet: bool = False
    regenerate: bool = False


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


def _same_time(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return a == b
    return datetime.fromisoformat(a) == datetime.fromisoformat(b)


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
    inputs = (ctx.plan or {}).get("inputs") or {}
    keys = {r.key for s in t.sections for r in required_inputs(s)}
    filled = {**ctx.plan_info, **inputs}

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
        sections=[SectionOut(key=s.key, title=s.title) for s in t.sections],
        prefilled={k: filled[k] for k in sorted(keys) if filled.get(k) not in (None, "", [], {})},
        missing_inputs=missing_inputs(t.sections, ctx.plan_info, inputs),
        eligibility=EligibilityOut(overall=overall),
        existing_plan=(
            ExistingPlan(plan_id=ctx.plan["id"], status=ctx.plan["status"], stale=_is_stale(ctx))
            if ctx.plan
            else None
        ),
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
    if t.source == "blocked":
        raise ApiError(
            422,
            "TEMPLATE_BLOCKED",
            "이 공고는 계획서를 생성할 수 없습니다.",
            {"blocked_reason": t.blocked_reason},
        )
    missing = missing_inputs(t.sections, ctx.plan_info, body.inputs)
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
        "template_source": t.source,
        "template_ref": t.ref,
        "variant": t.variant,
        "sections_def": [s.model_dump(mode="json") for s in t.sections],
        "inputs": body.inputs,
        "status": "queued",
        "step": None,
        "iteration": 0,
        "needs_info": [],
        "eligibility_overall": overall,
        "company_updated_at": ctx.company["updated_at"],
        "analyzed_hash": ctx.analysis.analyzed_hash,
        "models": {"generate": settings.LLM_MAIN, "evaluate": settings.LLM_EVAL},
        "prompt_version": PROMPT_VERSION,
        "warnings": ["default_template"] if t.default_notice else [],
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
    position = await enqueue(plan_id)
    return CreatePlanResponse(plan_id=plan_id, status="queued", queue_position=position)
