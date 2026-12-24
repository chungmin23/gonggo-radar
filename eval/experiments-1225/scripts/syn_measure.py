"""보조 100문항 측정 (문항당 1회).

    python syn_measure.py live <tape.json>                 # V3 해석을 새로 부르며 녹음 + 키워드만·벡터만·RAG
    python syn_measure.py nocat <tape.json>                # 원인 확인용: V3에서 해석이 붙인 분야 필터만 뺌 (LLM 비용 없음)
    python syn_measure.py v2 <tape.json> --code <V2 폴더>   # V2의 실제 코드에 같은 해석을 넣음

- 해석과 질문 임베딩은 한 번만 부르고 모든 방식에 똑같이 넣는다. 차이는 방식에서만 나온다.
- 되살릴 때는 녹음된 시간만큼 기다린다. 그래서 V2에서는 3초를 넘긴 해석이 실제처럼 실패한다.
- 조건은 search_eval.py와 같다: open_only=false, 캐시 끔, 상위 10건. RAG는 서비스 기본값인 상위 5건.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
MODE, TAPE = sys.argv[1], Path(sys.argv[2])
CODE = Path(sys.argv[4]) if "--code" in sys.argv else REPO
sys.path.insert(0, str(CODE / "apps" / "api"))

from shared.settings import Settings  # noqa: E402

Settings.model_config["env_file"] = REPO / "apps" / "api" / ".env"

import search.interpret as itp  # noqa: E402
from schemas.search import SearchFilters, SearchRequest  # noqa: E402
from search.service import SupabaseSearchRepo, run_search  # noqa: E402
from shared.db import get_db  # noqa: E402
from shared.settings import get_settings  # noqa: E402

assert Path(itp.__file__).is_relative_to(CODE), "다른 버전의 코드를 읽었다"
DATA = REPO / "eval" / "experiments-1225" / "data"
QUESTIONS = json.loads((REPO / "eval" / "search-questions-synthetic.json").read_text(encoding="utf-8"))["questions"]
TOP, CONCURRENCY = 10, 6


class Taped:
    """해석·임베딩을 녹음하거나 되살린다. 답 쓰기는 항상 실제로 부른다."""

    def __init__(self, live: Any, tape: list[dict[str, Any]], replay: bool):
        self.live, self.tape, self.replay = live, tape, replay
        self.pos = {"chat": 0, "embed": 0}

    async def _call(self, kind: str, fn: Any) -> Any:
        if self.replay:
            t = [x for x in self.tape if x["kind"] == kind][self.pos[kind]]
            self.pos[kind] += 1
            await asyncio.sleep(t["seconds"])
            if t["status"] != "ok":
                raise RuntimeError(t["status"])
            return t["out"]
        started, status, out = time.perf_counter(), "ok", None
        try:
            out = await fn()
            return out
        except asyncio.CancelledError:
            status = "timeout"
            raise
        except Exception as e:
            status = type(e).__name__
            raise
        finally:
            seconds = 60 if status == "timeout" else time.perf_counter() - started
            self.tape.append({"kind": kind, "seconds": seconds, "status": status, "out": out})

    async def chat_structured(self, **kw: Any) -> Any:
        if kw["response_model"].__name__ == "AnswerOutput":
            return await self.live.chat_structured(**kw)

        async def fn() -> Any:
            return (await self.live.chat_structured(**kw)).model_dump(mode="json")

        return kw["response_model"].model_validate(await self._call("chat", fn))

    async def embed(self, **kw: Any) -> Any:
        return await self._call("embed", lambda: self.live.embed(**kw))


class OneArm(SupabaseSearchRepo):
    """keyword·vector: 나머지 검색은 빈 목록을 준다. nocat: 둘 다 쓰되 분야 필터를 뺀다."""

    def __init__(self, db: Any, arm: str):
        super().__init__(db)
        self.arm = arm

    def _args(self, a: tuple) -> list[Any]:
        if self.arm != "nocat":
            return list(a)
        return [x.model_copy(update={"category_std": None}) if isinstance(x, SearchFilters) else x for x in a]

    def keyword(self, *a: Any) -> list[int]:
        return [] if self.arm == "vector" else super().keyword(*self._args(a))

    def vector(self, *a: Any) -> list[int]:
        return [] if self.arm == "keyword" else super().vector(*self._args(a))


async def gather(fn: Any) -> list[Any]:
    gate = asyncio.Semaphore(CONCURRENCY)

    async def one(q: dict[str, Any]) -> Any:
        async with gate:
            return await fn(q)

    return await asyncio.gather(*(one(q) for q in QUESTIONS))


async def main() -> None:
    s, db = get_settings(), get_db()
    key_of = {
        r["id"]: f"{r['source']}:{r['source_id']}"
        for start in (0, 1000)
        for r in db.table("announcements").select("id,source,source_id").order("id").range(start, start + 999).execute().data
    }

    def rank(items: list[Any], star: list[str]) -> int | None:
        return next(
            (n for n, i in enumerate(items, 1) if {key_of[i.id], *(key_of[d.id] for d in i.duplicates)} & set(star)), None
        )

    async def search(q: dict[str, Any], repo: Any, llm: Any) -> dict[str, Any]:
        started = time.perf_counter()
        res = await run_search(
            repo, llm, SearchRequest(query=q["query"], filters=SearchFilters(open_only=False), limit=TOP),
            small_model=s.LLM_SMALL, embedding_model=s.EMBEDDING_MODEL,
        )
        it = res.interpreted
        return {
            "id": q["id"], "star_rank": rank(res.items, q["star"]), "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "fallback": it.fallback, "query_type": it.query_type, "keywords": it.keywords, "region": it.filters.region,
            "category_std": it.filters.category_std, "top": [key_of[i.id] for i in res.items],
        }

    def save(name: str, body: Any) -> None:
        (DATA / f"07_{name}.json").write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

    if MODE == "v2":
        assert itp.TIMEOUT_SECONDS == 3.0
        tapes = json.loads(TAPE.read_text(encoding="utf-8"))
        save("V2", await gather(lambda q: search(q, SupabaseSearchRepo(db), Taped(None, tapes[q["id"]], True))))
        return

    if MODE == "nocat":
        tapes = json.loads(TAPE.read_text(encoding="utf-8"))
        save("nocat", await gather(lambda q: search(q, OneArm(db, "nocat"), Taped(None, tapes[q["id"]], True))))
        return

    sys.path.insert(0, str(REPO / "eval" / "rag-1225" / "scripts"))
    import run_rag
    from schemas.search import AnswerRequest
    from search.answer import SupabaseAnswerRepo, run_answer

    class Spy(run_rag.Spy):
        def _tag(self, kw: dict[str, Any]) -> dict[str, Any]:
            old = getattr(kw.get("ctx"), "prompt_version", None)
            return kw | {"ctx": run_rag.CallContext(prompt_version=f"syn1225|{old or 'embed'}")}

    tapes = {q["id"]: [] for q in QUESTIONS}

    async def v3(q: dict[str, Any]) -> dict[str, Any]:
        spy = Spy()
        row = await search(q, SupabaseSearchRepo(db), Taped(spy, tapes[q["id"]], False))
        return row | {"calls": spy.calls, "cost_usd": run_rag.cost(spy.calls)}

    save("V3", await gather(v3))
    TAPE.write_text(json.dumps(tapes, ensure_ascii=False), encoding="utf-8")
    print("V3 끝", flush=True)

    def one_arm(arm: str) -> Any:
        return gather(lambda q: search(q, OneArm(db, arm), Taped(None, tapes[q["id"]], True)))

    async def rag(q: dict[str, Any]) -> dict[str, Any]:
        spy = Spy()
        res = await run_answer(
            SupabaseSearchRepo(db), SupabaseAnswerRepo(db), Taped(spy, tapes[q["id"]], True),
            AnswerRequest(query=q["query"], filters=SearchFilters(open_only=False)),
            small_model=s.LLM_SMALL, main_model=s.LLM_MAIN, embedding_model=s.EMBEDDING_MODEL,
            timeout_seconds=s.SEARCH_ANSWER_TIMEOUT_SECONDS,
        )
        by_id = {i.id: i for i in res.items}
        out = res.model_dump(mode="json", include={"answer", "recommendations", "not_found", "warnings", "elapsed_ms"})
        return {
            "id": q["id"], "query": q["query"], "search_star_rank": rank(res.items, q["star"]),
            "rag_star_rank": rank([by_id[r.announcement_id] for r in res.recommendations], q["star"]),
            "items": [key_of[i.id] for i in res.items], **out, "llm_output": spy.raw,
            "calls": spy.calls, "answer_cost_usd": run_rag.cost(spy.calls),
        }

    save("keyword", await one_arm("keyword"))
    save("vector", await one_arm("vector"))
    print("한쪽만 끝", flush=True)
    rows = await gather(rag)
    text = run_rag.CONTACT.sub("(연락처 지움)", json.dumps(rows, ensure_ascii=False, indent=1))
    (DATA / "07_RAG.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    asyncio.run(main())
