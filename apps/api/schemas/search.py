"""공고 검색 요청·응답 (API_SPEC 4-1~4-3, 10-4, 10-9)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, field_validator

from schemas.announcement import CategoryStd, Source
from schemas.common import Schema

Region = Literal[
    "전국", "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
]  # fmt: skip
QueryType = Literal["keyword", "sentence", "question"]


class SearchFilters(Schema):
    open_only: bool = True
    region: list[Region] | None = None
    category_std: list[CategoryStd] | None = None
    source: list[Source] | None = None


class SearchRequest(Schema):
    query: str = Field("", max_length=200)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    limit: int = Field(20, ge=1, le=50)
    offset: int = Field(0, ge=0)
    company_id: int | None = None


class InterpretedFilters(Schema):
    """질문 해석 LLM 출력의 필터 (API_SPEC 10-4). 허용 목록 enum."""

    region: list[Region] | None
    category_std: list[CategoryStd] | None
    open_only: bool


class InterpretOutput(Schema):
    """질문 해석 Structured Output (API_SPEC 10-4)."""

    query_type: QueryType
    keywords: list[str] = Field(min_length=1, max_length=8)
    filters: InterpretedFilters


class Interpreted(Schema):
    query_type: QueryType | None
    keywords: list[str]
    filters: SearchFilters
    fallback: bool


class Duplicate(Schema):
    id: int
    source: Source
    detail_url: str


class Match(Schema):
    keyword_rank: int | None
    vector_rank: int | None
    score: float


class Precheck(Schema):
    status: Literal["ok", "check", "no"]
    reason: str


class SearchItem(Schema):
    id: int
    source: Source
    title: str
    organization: str | None
    category_std: CategoryStd
    region: list[str] | None
    apply_end: date | None
    apply_period_text: str | None
    d_day: int | None
    analysis_supported: bool
    duplicates: list[Duplicate]
    match: Match | None = None
    precheck: Precheck | None = None


class SearchResponse(Schema):
    mode: Literal["search", "browse"]
    interpreted: Interpreted | None
    items: list[SearchItem]
    total: int
    warnings: list[str] = Field(default_factory=list)
    message: str | None = None  # 0건일 때 안내 문구


class AnswerRequest(Schema):
    query: str = Field(min_length=1, max_length=200)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    top_k: int = Field(5, ge=1, le=8)
    company_id: int | None = None

    @field_validator("query")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("질문이 비어 있음")
        return v


class Citation(Schema):
    ref: str  # "공고번호:줄번호"
    quote: str


class RecommendationOutput(Schema):
    announcement_id: int
    rank: int
    reason: str
    citations: list[Citation]


class AnswerOutput(Schema):
    """근거 답변 Structured Output (API_SPEC 10-9). search/answer.py가 확인한 뒤 쓴다."""

    answer: str
    recommendations: list[RecommendationOutput]
    not_found: bool
    not_found_reason: str | None


class Recommendation(Schema):
    announcement_id: int
    rank: int
    title: str
    apply_end: date | None
    apply_period_text: str | None
    d_day: int | None
    detail_url: str
    reason: str
    citations: list[Citation]  # 원문에 있는 것이 확인된 인용만
    grounded: bool  # false = 근거 부족 (남은 인용 없음)


class NotFound(Schema):
    value: bool
    reason: str | None


class AnswerElapsed(Schema):
    search: int
    answer: int
    total: int


class AnswerResponse(Schema):
    answer: str | None  # 답 쓰기 실패·시간 초과면 null
    recommendations: list[Recommendation]
    not_found: NotFound
    warnings: list[str] = Field(default_factory=list)
    interpreted: Interpreted | None
    items: list[SearchItem]  # 근거로 쓴 검색 결과
    elapsed_ms: AnswerElapsed


class SourceOption(Schema):
    value: Source
    label: str


class FilterOptions(Schema):
    category_std: list[CategoryStd]
    region: list[Region]
    source: list[SourceOption]
