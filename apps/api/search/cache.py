"""질문 해석 저장 (FR-SRC-10, DATA_MODEL 3-8-1 `search_interpretations`).

기본은 꺼져 있다 (SEARCH_INTERPRET_CACHE). 켜면 같은 질문에 LLM을 다시 부르지 않고 저장한 해석을
쓴다. 흔들리지 않고 빠르지만 틀린 해석도 그대로 굳는다 (eval/search-baseline.md).
- 열쇠: 정규화한 질문 + 모델 + 프롬프트 버전. 셋 중 하나라도 바뀌면 새로 해석한다.
- 유효 기간 7일. 지난 행은 쓰지 않고, 새로 저장할 때 지운다.
- 사용자 id는 저장하지 않는다. 읽기·쓰기가 실패해도 검색은 계속한다.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)

TTL = timedelta(days=7)


class CacheStore(Protocol):
    def get(self, key: str) -> tuple[dict[str, Any], datetime] | None: ...
    def put(self, row: dict[str, Any], expired_before: datetime) -> None: ...


def normalize_query(query: str) -> str:
    return " ".join(query.split()).lower()


def cache_key(query_norm: str, model: str, prompt_version: str) -> str:
    return hashlib.sha256("\n".join([prompt_version, model, query_norm]).encode()).hexdigest()


class LLMCache:
    """저장소 + 유효 기간. 실패하면 없는 것으로 본다."""

    def __init__(self, store: CacheStore):
        self.store = store

    async def get[T: BaseModel](
        self,
        query: str,
        model: str,
        prompt_version: str,
        result_type: type[T],
        now: datetime | None = None,
    ) -> T | None:
        key = cache_key(normalize_query(query), model, prompt_version)
        try:
            hit = await asyncio.to_thread(self.store.get, key)
            if hit is None or (now or datetime.now(UTC)) - hit[1] >= TTL:
                return None
            return result_type.model_validate(hit[0])
        except ValidationError:  # 형식이 바뀐 옛 행
            return None
        except Exception as e:
            log.warning("질문 해석 저장 읽기 실패: %s", type(e).__name__)
            return None

    async def put(
        self,
        query: str,
        model: str,
        prompt_version: str,
        result: BaseModel,
        now: datetime | None = None,
    ) -> None:
        now = now or datetime.now(UTC)
        norm = normalize_query(query)
        row = {
            "key": cache_key(norm, model, prompt_version),
            "query_norm": norm,
            "model": model,
            "prompt_version": prompt_version,
            "result": result.model_dump(mode="json"),
            "created_at": now.isoformat(),
        }
        try:
            await asyncio.to_thread(self.store.put, row, now - TTL)
        except Exception as e:
            log.warning("질문 해석 저장 쓰기 실패: %s", type(e).__name__)


class SupabaseCacheStore:
    def __init__(self, db: Any):
        self.table = lambda: db.table("search_interpretations")

    def get(self, key: str) -> tuple[dict[str, Any], datetime] | None:
        rows = self.table().select("result,created_at").eq("key", key).execute().data
        if not rows:
            return None
        return rows[0]["result"], datetime.fromisoformat(rows[0]["created_at"])

    def put(self, row: dict[str, Any], expired_before: datetime) -> None:
        self.table().upsert(row, on_conflict="key").execute()
        self.table().delete().lt("created_at", expired_before.isoformat()).execute()
