"""공고 임베딩 (FR-COL-08, NFR-COL-08, TRD 4-1 5단계, TC-COL-04·13).

- 대상: 이 모델의 벡터 행이 없거나, 행의 `source_hash`가 공고의 `content_hash`와 다른 공고.
  (DATA_MODEL 3-2-1: `source_hash` = 벡터를 만들 때의 `content_hash`.)
- 임베딩 글: API_SPEC 10-3대로 `[제목] [분야] [대상] [요약] [해시태그]` (분야는 출처 원래 값,
  해시태그는 기업마당 원본 `hashtags`. K-Startup은 없음).
  다시 만드는 기준은 명세대로 content_hash다. 해시태그는 content_hash에 없어서
  해시태그만 바뀐 공고는 다시 임베딩하지 않는다 (나머지 칸이 바뀌면 함께 갱신됨).
- 너무 긴 글은 앞 MAX_CHARS 글자만 (모델 입력 상한 8,191토큰보다 넉넉히 작게).
- 배치당 최대 100건 (TRD 7장). 배치가 실패하면 1번 다시 시도하고, 그래도 실패하면 한 건씩 보내
  실패한 공고만 건너뛴다. 건너뛴 공고는 벡터가 없어서 다음 수집 때 자동으로 다시 대상이 된다
  (TC-COL-13).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)

BATCH_SIZE = 100
MAX_CHARS = 4000

Embedder = Callable[[Sequence[str]], Awaitable[list[list[float]]]]


class EmbedRepo(Protocol):
    def embed_rows(self) -> list[dict[str, Any]]: ...
    def embedding_hashes(self, model: str) -> dict[int, str]: ...
    def upsert_embeddings(self, rows: list[dict[str, Any]]) -> None: ...


def embed_text(a: dict[str, Any]) -> str:
    parts = [
        a.get("title"),
        f"분야: {a['category']}" if a.get("category") else None,
        f"대상: {a['target']}" if a.get("target") else None,
        a.get("summary"),
        f"해시태그: {a['hashtags']}" if a.get("hashtags") else None,
    ]
    return "\n".join(p.strip() for p in parts if p and p.strip())[:MAX_CHARS]


def targets(repo: EmbedRepo, model: str) -> list[dict[str, Any]]:
    have = repo.embedding_hashes(model)
    return [a for a in repo.embed_rows() if have.get(a["id"]) != a["content_hash"]]


@dataclass
class EmbedResult:
    targets: int = 0
    embedded: int = 0
    failed_ids: list[int] = field(default_factory=list)


async def _try(embed: Embedder, texts: list[str], attempts: int) -> list[list[float]] | None:
    for i in range(attempts):
        try:
            vectors = await embed(texts)
            if len(vectors) != len(texts):
                raise ValueError(f"벡터 수 {len(vectors)} ≠ 입력 수 {len(texts)}")
            return vectors
        except Exception as e:
            log.warning("임베딩 실패 (%d/%d, %d건): %s", i + 1, attempts, len(texts), e)
    return None


async def embed_pending(
    repo: EmbedRepo, embed: Embedder, model: str, batch_size: int = BATCH_SIZE
) -> EmbedResult:
    todo = targets(repo, model)
    out = EmbedResult(targets=len(todo))
    for start in range(0, len(todo), batch_size):
        batch = todo[start : start + batch_size]
        vectors = await _try(embed, [embed_text(a) for a in batch], attempts=2)
        if vectors is None:  # 배치 전체 실패 → 한 건씩 (한 건 때문에 전체가 멈추지 않게)
            vectors = []
            for a in batch:
                one = await _try(embed, [embed_text(a)], attempts=1)
                vectors.append(one[0] if one else None)
        rows = [
            {
                "announcement_id": a["id"],
                "model": model,
                "embedding": v,
                "source_hash": a["content_hash"],
            }
            for a, v in zip(batch, vectors, strict=True)
            if v is not None
        ]
        out.failed_ids += [a["id"] for a, v in zip(batch, vectors, strict=True) if v is None]
        if rows:
            repo.upsert_embeddings(rows)
            out.embedded += len(rows)
    return out


def openai_embedder(model: str) -> Embedder:
    """실제 OpenAI 호출. 호출마다 llm_calls에 purpose=collect_embed로 기록된다."""
    from llm.client import get_llm

    llm = get_llm()

    async def embed(texts: Sequence[str]) -> list[list[float]]:
        return await llm.embed(purpose="collect_embed", model=model, inputs=texts)

    return embed
