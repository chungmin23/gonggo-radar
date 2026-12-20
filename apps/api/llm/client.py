"""모든 LLM·임베딩 호출의 단일 경로 (TRD 5장: OpenAI SDK 직접 호출 금지).

호출마다 llm_calls에 1행을 남긴다 (DATA_MODEL 3-8). 성공·실패 모두 기록한다.
기록기(recorder)는 주입할 수 있어 테스트는 DB·네트워크 없이 기록을 확인한다.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID

from openai import AsyncOpenAI, BadRequestError
from pydantic import BaseModel

logger = logging.getLogger(__name__)

Purpose = Literal[
    "search_interpret",
    "search_embed",
    "collect_embed",
    "analysis_segment",
    "analysis_extract",
    "analysis_reextract",
    "eligibility_opinion",
    "plan_generate",
    "plan_improve",
    "plan_evaluate",
]

# 1M 토큰당 USD (input, output). TODO: 자리표시 값 — D1에 OpenAI 요금표·고정 모델 ID로 확인 후 교체
PRICES_PER_1M: dict[str, tuple[Decimal, Decimal]] = {
    "gpt-6-luna": (Decimal("0.10"), Decimal("0.40")),
    "gpt-6-sol": (Decimal("1.25"), Decimal("10.00")),
    "text-embedding-3-small": (Decimal("0.02"), Decimal("0")),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """요금표에 없는 모델은 0으로 기록하고 경고를 남긴다 (numeric(10,6))."""
    price = PRICES_PER_1M.get(model)
    if price is None:
        logger.warning("요금표에 없는 모델: %s (cost_usd=0 기록)", model)
        return Decimal("0")
    cost = (price[0] * input_tokens + price[1] * output_tokens) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CallContext:
    """llm_calls의 선택 FK. 아는 값만 넣는다."""

    prompt_version: str | None = None
    announcement_id: int | None = None
    job_id: int | None = None
    plan_id: int | None = None
    user_id: UUID | None = None


@dataclass(frozen=True)
class LLMCallRecord:
    purpose: str
    model: str
    prompt_version: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    status: Literal["ok", "error"]
    announcement_id: int | None = None
    job_id: int | None = None
    plan_id: int | None = None
    user_id: UUID | None = None

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row["cost_usd"] = str(self.cost_usd)
        row["user_id"] = str(self.user_id) if self.user_id else None
        return row


Recorder = Callable[[LLMCallRecord], None]


def supabase_recorder(record: LLMCallRecord) -> None:
    """기본 기록기: llm_calls INSERT (service role)."""
    from shared.db import get_db

    get_db().table("llm_calls").insert(record.to_row()).execute()


class LLMClient:
    def __init__(self, openai_client: Any | None = None, recorder: Recorder | None = None):
        if openai_client is None:
            from shared.settings import get_settings

            s = get_settings()
            openai_client = AsyncOpenAI(
                api_key=s.OPENAI_API_KEY,
                timeout=s.LLM_TIMEOUT_SECONDS,
                max_retries=s.LLM_MAX_RETRIES,
            )
        self._openai = openai_client
        self._recorder = recorder or supabase_recorder
        # temperature를 받지 않는 모델(추론형 등). 한 번 거절당하면 다음부터 빼고 요청한다
        self._no_temperature: set[str] = set()

    async def _parse(self, model: str, **kwargs: Any) -> Any:
        """temperature를 거절하는 모델이면 temperature를 빼고 1회 다시 요청 (NFR-PLN-04).

        재현성은 평가 캐시(eval_cache_key)가 지킨다. 다른 400은 그대로 실패로 둔다.
        """
        if model in self._no_temperature:
            kwargs.pop("temperature", None)
        try:
            return await self._openai.chat.completions.parse(model=model, **kwargs)
        except BadRequestError as e:
            if "temperature" not in kwargs or not _temperature_unsupported(e):
                raise
            logger.warning("temperature 미지원 모델: %s → 기본값으로 다시 요청", model)
            self._no_temperature.add(model)
            kwargs.pop("temperature")
            return await self._openai.chat.completions.parse(model=model, **kwargs)

    async def chat_structured[T: BaseModel](
        self,
        *,
        purpose: Purpose,
        model: str,
        messages: list[dict[str, Any]],
        response_model: type[T],
        ctx: CallContext | None = None,
        **kwargs: Any,
    ) -> T:
        """Structured Output: 응답을 response_model(Pydantic)로 받는다."""
        ctx = ctx or CallContext()
        started = time.perf_counter()
        in_tok = out_tok = 0
        try:
            resp = await self._parse(
                model, messages=messages, response_format=response_model, **kwargs
            )
            in_tok, out_tok = _usage(resp)
            message = resp.choices[0].message
            parsed = message.parsed
            if parsed is None:
                raise LLMError(f"구조화 응답 없음 (refusal={getattr(message, 'refusal', None)})")
        except Exception:
            await self._record(purpose, model, ctx, in_tok, out_tok, started, "error")
            raise
        await self._record(purpose, model, ctx, in_tok, out_tok, started, "ok")
        return parsed

    async def embed(
        self,
        *,
        purpose: Purpose,
        model: str,
        inputs: Sequence[str],
        ctx: CallContext | None = None,
    ) -> list[list[float]]:
        ctx = ctx or CallContext()
        started = time.perf_counter()
        in_tok = 0
        try:
            resp = await self._openai.embeddings.create(model=model, input=list(inputs))
            in_tok, _ = _usage(resp)
            vectors = [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
        except Exception:
            await self._record(purpose, model, ctx, in_tok, 0, started, "error")
            raise
        await self._record(purpose, model, ctx, in_tok, 0, started, "ok")
        return vectors

    async def _record(
        self,
        purpose: str,
        model: str,
        ctx: CallContext,
        in_tok: int,
        out_tok: int,
        started: float,
        status: Literal["ok", "error"],
    ) -> None:
        record = LLMCallRecord(
            purpose=purpose,
            model=model,
            prompt_version=ctx.prompt_version,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=estimate_cost(model, in_tok, out_tok),
            latency_ms=int((time.perf_counter() - started) * 1000),
            status=status,
            announcement_id=ctx.announcement_id,
            job_id=ctx.job_id,
            plan_id=ctx.plan_id,
            user_id=ctx.user_id,
        )
        # 기록 실패가 본 호출 결과를 막지 않게 한다
        try:
            await asyncio.to_thread(self._recorder, record)
        except Exception:
            logger.exception("llm_calls 기록 실패: purpose=%s model=%s", purpose, model)


class LLMError(Exception):
    pass


def _temperature_unsupported(e: BadRequestError) -> bool:
    """'temperature does not support 0 … Only the default (1) value is supported' 같은 400."""
    return getattr(e, "param", None) == "temperature" or "'temperature'" in str(e)


def _usage(resp: Any) -> tuple[int, int]:
    usage = getattr(resp, "usage", None)
    if usage is None:
        return 0, 0
    in_tok = getattr(usage, "prompt_tokens", None) or getattr(usage, "input_tokens", 0) or 0
    out_tok = getattr(usage, "completion_tokens", None) or getattr(usage, "output_tokens", 0) or 0
    return int(in_tok), int(out_tok)


_default: LLMClient | None = None


def get_llm() -> LLMClient:
    """앱 전역 기본 클라이언트 (FastAPI Depends로도 사용)."""
    global _default
    if _default is None:
        _default = LLMClient()
    return _default
