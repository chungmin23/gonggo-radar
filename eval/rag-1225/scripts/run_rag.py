"""근거 답변 평가: 20문항 × 1회 (FR-SRC-12). 실제 DB와 OpenAI를 쓴다.

    cd eval/rag-1225/scripts
    PYTHONUTF8=1 ../../../apps/api/.venv/Scripts/python run_rag.py 1            # 1회차 → data/run1.json
    PYTHONUTF8=1 ../../../apps/api/.venv/Scripts/python run_rag.py example "질문"  # 예시 1건

- 검색 1등과 RAG 1순위를 같은 요청 안에서 비교한다 (같은 검색 결과).
- 측정 조건은 search_eval.py와 같다: open_only=false, 캐시 끔. top_k는 서비스 기본값 5.
- 예시는 서비스 기본값(접수 중인 공고만)으로 부른다.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "eval" / "rag-1225" / "data"
sys.path.insert(0, str(REPO / "apps" / "api"))

from llm.client import CallContext, LLMClient, supabase_recorder  # noqa: E402
from schemas.search import AnswerOutput, AnswerRequest, SearchFilters  # noqa: E402
from scripts.search_eval import load_questions  # noqa: E402
from search.answer import SupabaseAnswerRepo, run_answer  # noqa: E402
from search.service import SupabaseSearchRepo  # noqa: E402
from shared.db import get_db  # noqa: E402
from shared.settings import get_settings  # noqa: E402

CONCURRENCY = 2
# 2026-12-24 OpenAI 공식 가격 (100만 토큰당 달러: 입력, 출력). 코드의 단가는 임시 값이라 쓰지 않는다
OFFICIAL = {"gpt-6-luna": (0.10, 0.50), "text-embedding-3-small": (0.02, 0)}
CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b0\d{1,2}[-). ]+\d{3,4}-\d{4}")


class Spy:
    """호출 기록에 평가 이름을 붙이고, 확인 전 LLM 출력과 토큰 수를 남긴다 (요청 1건에 1개)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.raw: dict[str, Any] | None = None
        self.llm = LLMClient(recorder=self._record)

    def _record(self, rec: Any) -> None:
        keys = "purpose model prompt_version input_tokens output_tokens latency_ms status"
        self.calls.append({k: getattr(rec, k) for k in keys.split()})
        supabase_recorder(rec)

    def _tag(self, kw: dict[str, Any]) -> dict[str, Any]:
        old = getattr(kw.get("ctx"), "prompt_version", None)
        return kw | {"ctx": CallContext(prompt_version=f"rag1225|{old or 'embed'}")}

    async def chat_structured(self, **kw: Any) -> Any:
        out = await self.llm.chat_structured(**self._tag(kw))
        if kw["response_model"] is AnswerOutput:
            self.raw = out.model_dump(mode="json")
        return out

    async def embed(self, **kw: Any) -> Any:
        return await self.llm.embed(**self._tag(kw))


def cost(calls: list[dict[str, Any]]) -> float:
    return sum(
        c["input_tokens"] * OFFICIAL[c["model"]][0] + c["output_tokens"] * OFFICIAL[c["model"]][1]
        for c in calls
    ) / 1e6


async def ask(query: str, open_only: bool) -> dict[str, Any]:
    s, db, spy = get_settings(), get_db(), Spy()
    res = await run_answer(
        SupabaseSearchRepo(db),
        SupabaseAnswerRepo(db),
        spy,
        AnswerRequest(query=query, filters=SearchFilters(open_only=open_only)),
        small_model=s.LLM_SMALL,
        main_model=s.LLM_MAIN,
        embedding_model=s.EMBEDDING_MODEL,
        timeout_seconds=s.SEARCH_ANSWER_TIMEOUT_SECONDS,
    )
    return {
        "query": query,
        "response": res.model_dump(mode="json"),
        "llm_output": spy.raw,
        "calls": spy.calls,
        "cost_usd": cost(spy.calls),
    }


def save(name: str, body: Any) -> None:
    text = CONTACT.sub("(연락처 지움)", json.dumps(body, ensure_ascii=False, indent=1))
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")


async def evaluate(run: str) -> None:
    db = get_db()
    gate = asyncio.Semaphore(CONCURRENCY)

    async def one(q: dict[str, Any]) -> dict[str, Any]:
        async with gate:
            row = await ask(q["query"], open_only=False)
        items = row["response"]["items"]
        ids = [i["id"] for i in items] + [d["id"] for i in items for d in i["duplicates"]]
        data = db.table("announcements").select("id,source,source_id").in_("id", ids).execute().data
        key = {r["id"]: f"{r['source']}:{r['source_id']}" for r in data}
        star = next(g.keys for g in q["gold"] if g.star)
        stars = [
            i["id"] for i in items if {key[i["id"]], *(key[d["id"]] for d in i["duplicates"])} & star
        ]
        shown = [i["id"] for i in items]
        recs = [r["announcement_id"] for r in row["response"]["recommendations"]]
        return {
            "id": q["id"],
            "search_star_rank": next((n for n, x in enumerate(shown, 1) if x in stars), None),
            "rag_star_rank": next((n for n, x in enumerate(recs, 1) if x in stars), None),
            **row,
        }

    save(f"run{run}", await asyncio.gather(*(one(q) for q in load_questions())))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    if sys.argv[1] == "example":
        out = asyncio.run(ask(sys.argv[2], open_only=True))
        if len(sys.argv) > 3:
            save(sys.argv[3], out)
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        asyncio.run(evaluate(sys.argv[1]))
