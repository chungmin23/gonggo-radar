"""공고 검색·목록 (FR-SRC-01~09, TRD 4-2, API_SPEC 4-1).

질문 있음: 질문 해석 ∥ 질문 임베딩 → 키워드 RPC(원문 단어 + 해석 키워드) ∥ 의미 RPC
  (각 50건) → RRF → 중복 묶기 → 상위 limit.
질문 없음: search_browse RPC (필터 + 마감 임박순, 중복 묶기) → offset 페이지.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from schemas.search import (
    Duplicate,
    Interpreted,
    Match,
    Precheck,
    SearchFilters,
    SearchItem,
    SearchRequest,
    SearchResponse,
)
from search import fuse
from search.cache import LLMCache
from search.fuse import group_duplicates, rrf
from search.interpret import (
    InterpretResult,
    interpret,
    is_short_keywords,
    search_keywords,
    without_interpret,
)
from shared.ksic import NATIONWIDE, split_area
from shared.settings import get_settings

log = logging.getLogger(__name__)

CANDIDATES = 50  # 각 검색 상위 50건 (TRD 4-2 5단계)
KST = timedelta(hours=9)
EMPTY_MESSAGE = "조건에 맞는 공고가 없어요. 검색어를 줄이거나 필터를 풀어 보세요."
ITEM_COLUMNS = (
    "id,source,title,organization,category_std,region,apply_end,apply_period_text,"
    "duplicate_of,detail_url"
)


class SearchRepo(Protocol):
    def keyword(self, keywords: list[str], f: SearchFilters, n: int) -> list[int]: ...
    def vector(self, embedding: list[float], model: str, f: SearchFilters, n: int) -> list[int]: ...
    def browse(self, f: SearchFilters, limit: int, offset: int) -> tuple[list[int], int]: ...
    def rows(self, ids: list[int]) -> list[dict[str, Any]]: ...
    def linked_to(self, bizinfo_ids: list[int]) -> list[dict[str, Any]]: ...


def escape_like(word: str) -> str:
    """ILIKE 패턴 문자(\\ % _)를 글자 그대로 찾게 (NFR-SRC-04, TC-SRC-08)."""
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def today_kst(now: datetime | None = None) -> date:
    return ((now or datetime.now(UTC)) + KST).date()


def merge_filters(user: SearchFilters, it: InterpretResult) -> SearchFilters:
    """사용자가 보낸 필터가 질문에서 뽑은 필터보다 우선 (FR-SRC-03)."""
    sent = user.model_fields_set
    return SearchFilters(
        open_only=user.open_only if "open_only" in sent or it.open_only is None else it.open_only,
        region=user.region if user.region is not None else it.region,  # type: ignore[arg-type]
        category_std=user.category_std if user.category_std is not None else it.category_std,  # type: ignore[arg-type]
        source=user.source,
    )


def soft_category_on() -> bool:
    """AI가 고른 분야를 가산점으로만 쓸지 (기본 켜짐). 라우터가 의존성으로 받는다."""
    return get_settings().SEARCH_SOFT_CATEGORY


SIGUNGU_NOTE = "시군구·다른 자격은 자격 판정에서 확인"


def precheck(ann_region: list[str] | None, company_region: str | None) -> Precheck:
    """사전 확인(참고). MVP는 시도만 비교 (FR-SRC-09, API_SPEC 4-1).

    지역 값은 판정과 같은 "시도" 또는 "시도 시군구" 형식 (shared.ksic.split_area).
    공고가 시군구까지 정했으면 시도로만 비교하고, reason에 SIGUNGU_NOTE를 붙인다.
    """
    if not ann_region or not company_region:
        return Precheck(status="check", reason="지역 정보가 없어 확인이 필요해요")
    areas = [split_area(v) for v in ann_region]
    sidos = {sido for sido, _ in areas}
    note = f" ({SIGUNGU_NOTE})" if any(sgg for _, sgg in areas) else ""
    if NATIONWIDE in sidos or company_region in sidos:
        return Precheck(status="ok", reason=f"지역이 맞음{note}")
    return Precheck(
        status="no",
        reason=f"지역이 맞지 않음 (공고: {', '.join(ann_region)}, 기업: {company_region}){note}",
    )


def build_items(
    repo: SearchRepo,
    ids: list[int],
    today: date,
    matches: dict[int, Match] | None = None,
    company_region: str | None = None,
    with_precheck: bool = False,
) -> list[SearchItem]:
    if not ids:
        return []
    rows = {r["id"]: r for r in repo.rows(ids)}
    dup_targets = [r["duplicate_of"] for r in rows.values() if r.get("duplicate_of")]
    biz_ids = [i for i in ids if rows.get(i, {}).get("source") == "bizinfo"]
    linked = repo.linked_to(biz_ids) if biz_ids else []
    targets = {r["id"]: r for r in repo.rows(dup_targets)} if dup_targets else {}
    items = []
    for i in ids:
        r = rows.get(i)
        if r is None:
            continue
        dups = [
            Duplicate(id=k["id"], source=k["source"], detail_url=k["detail_url"])
            for k in linked
            if k["duplicate_of"] == i
        ]
        t = targets.get(r.get("duplicate_of"))
        if t:
            dups.append(Duplicate(id=t["id"], source=t["source"], detail_url=t["detail_url"]))
        end = date.fromisoformat(r["apply_end"]) if r.get("apply_end") else None
        items.append(
            SearchItem(
                id=r["id"],
                source=r["source"],
                title=r["title"],
                organization=r.get("organization"),
                category_std=r["category_std"],
                region=r.get("region") or None,
                apply_end=end,
                apply_period_text=r.get("apply_period_text"),
                d_day=(end - today).days if end else None,
                analysis_supported=r["source"] == "bizinfo" or bool(r.get("duplicate_of")),
                duplicates=dups,
                match=(matches or {}).get(i),
                precheck=precheck(r.get("region"), company_region) if with_precheck else None,
            )
        )
    return items


async def run_search(
    repo: SearchRepo,
    llm: Any,
    req: SearchRequest,
    *,
    small_model: str,
    embedding_model: str,
    soft_category: bool = False,
    company_region: str | None = None,
    with_precheck: bool = False,
    now: datetime | None = None,
    cache: LLMCache | None = None,
    skip_interpret_short: bool = False,
    keyword_base_by_type: bool = False,
) -> SearchResponse:
    today = today_kst(now)
    query = req.query.strip()
    if not query:
        ids, total = await asyncio.to_thread(repo.browse, req.filters, req.limit, req.offset)
        items = await asyncio.to_thread(
            build_items, repo, ids, today, None, company_region, with_precheck
        )
        return SearchResponse(
            mode="browse",
            interpreted=None,
            items=items,
            total=total,
            message=None if items else EMPTY_MESSAGE,
        )

    async def embed_query() -> list[float] | None:
        try:
            vecs = await llm.embed(purpose="search_embed", model=embedding_model, inputs=[query])
            return vecs[0]
        except Exception as e:  # 의미 검색만 생략 (FR-SRC-08)
            log.warning("질문 임베딩 실패: %s", type(e).__name__)
            return None

    async def interpret_query() -> InterpretResult:
        if skip_interpret_short and is_short_keywords(query):
            return without_interpret(query)
        return await interpret(llm, small_model, query, cache)

    it, vec = await asyncio.gather(interpret_query(), embed_query())
    filters = merge_filters(req.filters, it)
    words = search_keywords(query, it.keywords, it.query_type, keyword_base_by_type)
    keywords = [escape_like(k) for k in words]

    warnings: list[str] = []
    # AI가 고른 분야로는 거르지 않고 가산점만 준다. 사용자가 고른 분야는 그대로 거른다
    liked: set[str] = set()
    if soft_category and req.filters.category_std is None and filters.category_std:
        liked = set(filters.category_std)
        filters = filters.model_copy(update={"category_std": None})
    kw_task = asyncio.to_thread(repo.keyword, keywords, filters, CANDIDATES)
    if vec is None:
        warnings.append("vector_skipped")
        kw_ids, vec_ids = await kw_task, []
    else:
        vec_task = asyncio.to_thread(repo.vector, vec, embedding_model, filters, CANDIDATES)
        kw_ids, vec_ids = await asyncio.gather(kw_task, vec_task)

    fused = rrf(kw_ids, vec_ids)
    dup_of = {}
    if fused:
        heads = await asyncio.to_thread(repo.rows, [f.id for f in fused])
        dup_of = {r["id"]: r.get("duplicate_of") for r in heads}
        if liked:
            category_of = {r["id"]: r["category_std"] for r in heads}
            fused = fuse.boost_category(fused, category_of, liked, fuse.CATEGORY_BONUS)
    groups = group_duplicates(fused, dup_of)[: req.limit]
    matches = {
        g.id: Match(keyword_rank=g.keyword_rank, vector_rank=g.vector_rank, score=round(g.score, 4))
        for g in groups
    }
    items = await asyncio.to_thread(
        build_items, repo, [g.id for g in groups], today, matches, company_region, with_precheck
    )
    return SearchResponse(
        mode="search",
        interpreted=Interpreted(
            query_type=it.query_type, keywords=it.keywords, filters=filters, fallback=it.fallback
        ),
        items=items,
        total=len(items),
        warnings=warnings,
        message=None if items else EMPTY_MESSAGE,
    )


def _rpc_filters(f: SearchFilters) -> dict[str, Any]:
    return {
        "open_only": f.open_only,
        "regions": list(f.region) if f.region else None,
        "categories": list(f.category_std) if f.category_std else None,
        "sources": list(f.source) if f.source else None,
    }


class SupabaseSearchRepo:
    def __init__(self, db: Any):
        self.db = db

    def keyword(self, keywords: list[str], f: SearchFilters, n: int) -> list[int]:
        params = {"keywords": keywords, "match_count": n, **_rpc_filters(f)}
        return [r["id"] for r in self.db.rpc("search_keyword", params).execute().data]

    def vector(self, embedding: list[float], model: str, f: SearchFilters, n: int) -> list[int]:
        params = {
            "query_embedding": embedding,
            "model_name": model,
            "match_count": n,
            **_rpc_filters(f),
        }
        return [r["id"] for r in self.db.rpc("search_vector", params).execute().data]

    def browse(self, f: SearchFilters, limit: int, offset: int) -> tuple[list[int], int]:
        params = {"match_count": limit, "match_offset": offset, **_rpc_filters(f)}
        data = self.db.rpc("search_browse", params).execute().data
        if not data and offset > 0:  # 마지막 페이지 너머: 전체 건수만 다시 확인
            head = self.db.rpc("search_browse", params | {"match_offset": 0, "match_count": 1})
            data0 = head.execute().data
            return [], data0[0]["total"] if data0 else 0
        return [r["id"] for r in data], data[0]["total"] if data else 0

    def rows(self, ids: list[int]) -> list[dict[str, Any]]:
        if not ids:
            return []
        return self.db.table("announcements").select(ITEM_COLUMNS).in_("id", ids).execute().data

    def linked_to(self, bizinfo_ids: list[int]) -> list[dict[str, Any]]:
        if not bizinfo_ids:
            return []
        res = (
            self.db.table("announcements")
            .select("id,source,detail_url,duplicate_of")
            .in_("duplicate_of", bizinfo_ids)
            .execute()
        )
        return res.data
