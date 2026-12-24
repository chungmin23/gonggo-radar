"""공고 검색 API (API_SPEC 4-1 `POST /v1/search`, 4-2 `GET /v1/search/filters`,
4-3 `POST /v1/search/answer`).
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, get_args

from fastapi import APIRouter, Depends

from auth.deps import CurrentUserDep
from auth.ownership import get_readable_company
from llm.client import get_llm
from schemas.announcement import CategoryStd
from schemas.search import (
    AnswerRequest,
    AnswerResponse,
    FilterOptions,
    Region,
    SearchRequest,
    SearchResponse,
    SourceOption,
)
from search.answer import AnswerRepo, SupabaseAnswerRepo, run_answer
from search.cache import LLMCache, SupabaseCacheStore
from search.service import SearchRepo, SupabaseSearchRepo, run_search, soft_category_on
from shared.db import get_db
from shared.settings import get_settings

router = APIRouter(tags=["search"])


def get_search_repo() -> SearchRepo:
    return SupabaseSearchRepo(get_db())


def get_answer_repo() -> AnswerRepo:
    return SupabaseAnswerRepo(get_db())


def get_search_llm() -> Any:
    return get_llm()


def get_search_cache() -> LLMCache | None:
    """기본은 None (매번 새로 해석). SEARCH_INTERPRET_CACHE=true일 때만 저장해 다시 쓴다."""
    if not get_settings().SEARCH_INTERPRET_CACHE:
        return None
    return LLMCache(SupabaseCacheStore(get_db()))


def get_company_loader():
    """company_id → 기업 소재지. 남의 기업은 404 (auth/ownership.py)."""

    def load(user, company_id: int) -> str | None:
        return get_readable_company(get_db(), user, company_id, "id,region").get("region")

    return load


@router.post("/v1/search", response_model=SearchResponse, response_model_exclude_none=False)
async def search(
    req: SearchRequest,
    user: CurrentUserDep,
    repo: Annotated[SearchRepo, Depends(get_search_repo)],
    llm: Annotated[Any, Depends(get_search_llm)],
    cache: Annotated[Any, Depends(get_search_cache)],
    load_company: Annotated[Any, Depends(get_company_loader)],
    soft_category: Annotated[bool, Depends(soft_category_on)],
) -> SearchResponse:
    s = get_settings()
    company_region = None
    if req.company_id is not None:
        company_region = await asyncio.to_thread(load_company, user, req.company_id)
    return await run_search(
        repo,
        llm,
        req,
        small_model=s.LLM_SMALL,
        embedding_model=s.EMBEDDING_MODEL,
        soft_category=soft_category,
        company_region=company_region,
        with_precheck=req.company_id is not None,
        cache=cache,
        skip_interpret_short=s.SEARCH_SKIP_INTERPRET_SHORT,
        keyword_base_by_type=s.SEARCH_KEYWORD_BASE_BY_TYPE,
    )


@router.post("/v1/search/answer", response_model=AnswerResponse)
async def answer(
    req: AnswerRequest,
    user: CurrentUserDep,
    repo: Annotated[SearchRepo, Depends(get_search_repo)],
    answer_repo: Annotated[AnswerRepo, Depends(get_answer_repo)],
    llm: Annotated[Any, Depends(get_search_llm)],
    cache: Annotated[Any, Depends(get_search_cache)],
    load_company: Annotated[Any, Depends(get_company_loader)],
    soft_category: Annotated[bool, Depends(soft_category_on)],
) -> AnswerResponse:
    s = get_settings()
    company_region = None
    if req.company_id is not None:
        company_region = await asyncio.to_thread(load_company, user, req.company_id)
    return await run_answer(
        repo,
        answer_repo,
        llm,
        req,
        small_model=s.LLM_SMALL,
        main_model=s.LLM_MAIN,
        embedding_model=s.EMBEDDING_MODEL,
        soft_category=soft_category,
        timeout_seconds=s.SEARCH_ANSWER_TIMEOUT_SECONDS,
        company_region=company_region,
        cache=cache,
    )


@router.get("/v1/search/filters", response_model=FilterOptions)
async def filters(_: CurrentUserDep) -> FilterOptions:
    return FilterOptions(
        category_std=list(get_args(CategoryStd)),
        region=list(get_args(Region)),
        source=[
            SourceOption(value="bizinfo", label="기업마당"),
            SourceOption(value="kstartup", label="K-Startup"),
        ],
    )
