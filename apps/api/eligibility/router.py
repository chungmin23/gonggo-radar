"""자격 판정 API (API_SPEC 7-2, 8-1, 8-2; FR-ELG-01~15)."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from auth.deps import CurrentUserDep
from eligibility.service import (
    EligibilityRepo,
    SupabaseEligibilityRepo,
    judge_code_only,
    load_analysis,
    resolve_target,
)
from schemas.eligibility import EligibilityRequest, EligibilityResponse
from shared.db import get_db
from shared.ksic import (
    BUSINESS_STATUS,
    COMPANY_SIZES,
    EXTRA_FIELDS,
    KSIC_SECTIONS,
    REGIONS,
    SIGUNGU_COLUMNS,
    drop_invalid_sigungu,
    valid_sigungu,
)
from shared.sigungu import SIGUNGU

router = APIRouter(tags=["eligibility"])


def get_eligibility_repo() -> EligibilityRepo:
    return SupabaseEligibilityRepo(get_db())


def get_opinion_llm() -> tuple[Any, str]:
    """정성 의견용 LLM과 모델 (LLM_SMALL). 테스트는 가짜로 바꾼다."""
    from llm.client import get_llm
    from shared.settings import get_settings

    return get_llm(), get_settings().LLM_SMALL


RepoDep = Annotated[EligibilityRepo, Depends(get_eligibility_repo)]
OpinionLLMDep = Annotated[tuple[Any, str], Depends(get_opinion_llm)]


async def _db(fn, *args):  # noqa: ANN001, ANN202
    return await asyncio.to_thread(fn, *args)


@router.post("/v1/eligibility", response_model=EligibilityResponse)
async def judge(
    body: EligibilityRequest,
    user: CurrentUserDep,
    repo: RepoDep,
    opinion_llm: OpinionLLMDep,
    background: BackgroundTasks,
) -> EligibilityResponse:
    announcement = await _db(resolve_target, repo, body.announcement_id)
    company = await _db(repo.company, user, body.company_id)  # 내 기업 또는 샘플, 아니면 404
    company = drop_invalid_sigungu(company)
    analysis = await _db(load_analysis, repo, announcement)
    result = judge_code_only(analysis, announcement, company, body.company_id)
    from eligibility.opinion import attach_opinions

    llm, model = opinion_llm
    return await attach_opinions(
        result, analysis, company, repo, user, llm=llm, model=model, background=background
    )


# ---- 미리보기 (8-2): 저장 전 값, 코드만 ----


class PreviewProfile(BaseModel):
    """company_profiles와 같은 형식 (저장 전 값). id·owner_id 등 모르는 키는 버린다."""

    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    is_pre_founder: bool | None = None
    founded_at: str | None = None
    founder_birth: str | None = None
    business_status: str | None = None
    is_registered: bool | None = None
    region: str | None = None
    region_sigungu: str | None = None
    founder_region: str | None = None
    founder_sigungu: str | None = None
    company_size: str | None = None
    annual_revenue: int | None = Field(default=None, ge=0)
    employee_count: int | None = Field(default=None, ge=0)
    industry_ksic: str | None = None
    extra_fields: dict[str, Any] = Field(default_factory=dict)
    planned_changes: list[dict[str, Any]] = Field(default_factory=list)
    answers: dict[str, Any] = Field(default_factory=dict)

    # DB check 제약과 같은 검사 (API_SPEC 8-2: check 제약에 걸리는 값은 400)
    @field_validator("region", "founder_region")
    @classmethod
    def _region(cls, v: str | None) -> str | None:
        if v is not None and v not in REGIONS:
            raise ValueError("지역은 시도 표준명이어야 합니다")
        return v

    @field_validator("industry_ksic")
    @classmethod
    def _ksic(cls, v: str | None) -> str | None:
        if v is not None and v not in KSIC_SECTIONS:
            raise ValueError("업종은 KSIC 대분류 코드(A~U)여야 합니다")
        return v

    @field_validator("business_status")
    @classmethod
    def _status(cls, v: str | None) -> str | None:
        if v is not None and v not in BUSINESS_STATUS:
            raise ValueError("영업 상태 값이 올바르지 않습니다")
        return v

    @field_validator("company_size")
    @classmethod
    def _size(cls, v: str | None) -> str | None:
        if v is not None and v not in COMPANY_SIZES:
            raise ValueError("기업 규모 값이 올바르지 않습니다")
        return v

    # 시군구 오류는 그 필드 이름으로 돌려준다 (웹이 칸 옆에 표시). 시도 필드가 먼저 선언돼 있어야 함
    @field_validator("region_sigungu", "founder_sigungu")
    @classmethod
    def _sigungu(cls, v: str | None, info: ValidationInfo) -> str | None:
        sido = info.data.get(SIGUNGU_COLUMNS[info.field_name])
        if not valid_sigungu(sido, v):
            raise ValueError("시군구가 고른 시도에 속하지 않습니다")
        return v


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    announcement_id: int
    profile: PreviewProfile


@router.post("/v1/eligibility/preview", response_model=EligibilityResponse)
async def preview(body: PreviewRequest, _: CurrentUserDep, repo: RepoDep) -> EligibilityResponse:
    """TC-ELG-10: 저장하지 않고, LLM을 부르지 않고, 의견 캐시도 읽지 않는다."""
    announcement = await _db(resolve_target, repo, body.announcement_id)
    analysis = await _db(load_analysis, repo, announcement)
    result = judge_code_only(analysis, announcement, body.profile.model_dump(), None)
    if any(c.reason == "qualitative" for c in result.conditions):
        result.warnings.append("opinion_after_save")
    return result


# ---- 기업 저장 전 검사 (7-3) ----


class ValidateResult(BaseModel):
    ok: bool


@router.post("/v1/companies/validate", response_model=ValidateResult)
async def validate_company(body: PreviewProfile, _: CurrentUserDep) -> ValidateResult:
    """웹이 Supabase에 저장하기 전에 부른다. DB check가 없는 시군구의 시도 짝도 검사 (400)."""
    return ValidateResult(ok=True)


# ---- 기업 입력 선택지 (7-2) ----


class Option(BaseModel):
    value: str
    label: str


class KsicOption(BaseModel):
    code: str
    label: str


class ExtraFieldOption(BaseModel):
    key: str
    label: str
    type: str
    options: list[str] | None = None


class CompanyOptions(BaseModel):
    industry_ksic: list[KsicOption]
    region: list[str]
    sigungu: dict[str, list[str]]  # 시도 → 시군구 (region_sigungu·founder_sigungu 선택지)
    company_size: list[Option]
    business_status: list[Option]
    extra_fields: list[ExtraFieldOption]


@router.get("/v1/companies/options", response_model=CompanyOptions)
async def company_options(_: CurrentUserDep) -> CompanyOptions:
    return CompanyOptions(
        industry_ksic=[KsicOption(code=c, label=label) for c, label in KSIC_SECTIONS.items()],
        region=list(REGIONS),
        sigungu={sido: list(names) for sido, names in SIGUNGU.items()},
        company_size=[Option(value=k, label=v) for k, v in COMPANY_SIZES.items()],
        business_status=[Option(value=k, label=v) for k, v in BUSINESS_STATUS.items()],
        extra_fields=[
            ExtraFieldOption(key=k, label=s["label"], type=s["type"], options=s.get("options"))
            for k, s in EXTRA_FIELDS.items()
        ],
    )
