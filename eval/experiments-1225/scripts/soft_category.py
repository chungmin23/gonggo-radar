"""실험 08: 분야 필터(끔) vs 분야 가산점(켬). 20문항 3회, 100문항 1회.

    python soft_category.py run <100문항 녹음 tape.json>

- 해석과 임베딩은 한 번 녹음해 모든 방식에 똑같이 넣는다. 20문항은 새로 3회 녹음하고, 100문항은
  07에서 녹음한 것을 쓴다. 그래서 100문항의 "끔"은 07의 V3와 순위가 같아야 한다 (코드로 확인).
- 켬의 가산점은 코드에 정한 값(fuse.CATEGORY_BONUS = 1등 점수의 1/4) 하나다. 다른 크기는 참고로만 잰다.
- RAG: 100문항의 "끔"은 07_RAG.json을 그대로 쓰고, 나머지는 새로 부른다.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

import syn_measure as sm  # 같은 인자 순서(모드, 녹음 파일)를 쓴다

sys.path.insert(0, str(sm.REPO / "eval" / "rag-1225" / "scripts"))
import run_rag  # noqa: E402

from schemas.search import AnswerRequest, SearchFilters, SearchRequest  # noqa: E402
from scripts.search_eval import load_questions  # noqa: E402
from search import fuse  # noqa: E402
from search.answer import SupabaseAnswerRepo, run_answer  # noqa: E402
from search.service import SupabaseSearchRepo, run_search  # noqa: E402

PER_VOTE = 1 / (fuse.RRF_K + 1)
ARMS = {"off": None, "on": fuse.CATEGORY_BONUS, "x0": 0.0, "x0.1": 0.1 * PER_VOTE, "x0.5": 0.5 * PER_VOTE, "x1": PER_VOTE}
CONCURRENCY = 10
TAG = "soft1225"


class Spy(run_rag.Spy):
    def _tag(self, kw: dict[str, Any]) -> dict[str, Any]:
        old = getattr(kw.get("ctx"), "prompt_version", None)
        return kw | {"ctx": run_rag.CallContext(prompt_version=f"{TAG}|{old or 'embed'}")}


class Fast(sm.Taped):
    """기다리지 않고 되살린다 (순위만 본다). 시간 초과로 녹음된 해석은 시간 초과로 실패시킨다."""

    async def _call(self, kind: str, fn: Any) -> Any:
        if not self.replay:
            return await super()._call(kind, fn)
        t = [x for x in self.tape if x["kind"] == kind][self.pos[kind]]
        self.pos[kind] += 1
        if t["status"] != "ok":
            raise TimeoutError if t["status"] == "timeout" else RuntimeError(t["status"])
        return t["out"]


async def main() -> None:
    s, db = sm.get_settings(), sm.get_db()
    key_of = {
        r["id"]: f"{r['source']}:{r['source_id']}"
        for start in (0, 1000)
        for r in db.table("announcements").select("id,source,source_id").order("id").range(start, start + 999).execute().data
    }
    old = [{"id": q["id"], "query": q["query"], "star": [k for g in q["gold"] if g.star for k in g.keys]} for q in load_questions()]
    assert len(old) == 20 and all(q["star"] for q in old)
    spent = 0.0

    def rank(items: list[Any], star: list[str]) -> int | None:
        return next((n for n, i in enumerate(items, 1) if {key_of[i.id], *(key_of[d.id] for d in i.duplicates)} & set(star)), None)

    async def each(qs: list[dict[str, Any]], fn: Any) -> list[Any]:
        gate = asyncio.Semaphore(CONCURRENCY)

        async def one(q: dict[str, Any]) -> Any:
            async with gate:
                return await fn(q)

        return await asyncio.gather(*(one(q) for q in qs))

    def searcher(tapes: dict[str, list], soft: bool, live: bool = False) -> Any:
        async def fn(q: dict[str, Any]) -> dict[str, Any]:
            nonlocal spent
            spy = Spy()
            res = await run_search(
                SupabaseSearchRepo(db), Fast(spy, tapes[q["id"]], not live),
                SearchRequest(query=q["query"], filters=SearchFilters(open_only=False), limit=sm.TOP),
                small_model=s.LLM_SMALL, embedding_model=s.EMBEDDING_MODEL, soft_category=soft,
            )
            spent += run_rag.cost(spy.calls)
            f = res.interpreted
            return {"id": q["id"], "star_rank": rank(res.items, q["star"]), "fallback": f.fallback,
                    "category_std": f.filters.category_std, "top": [key_of[i.id] for i in res.items]}

        return fn

    def answerer(tapes: dict[str, list], soft: bool) -> Any:
        async def fn(q: dict[str, Any]) -> dict[str, Any]:
            nonlocal spent
            spy = Spy()
            res = await run_answer(
                SupabaseSearchRepo(db), SupabaseAnswerRepo(db), Fast(spy, tapes[q["id"]], True),
                AnswerRequest(query=q["query"], filters=SearchFilters(open_only=False)),
                small_model=s.LLM_SMALL, main_model=s.LLM_MAIN, embedding_model=s.EMBEDDING_MODEL,
                timeout_seconds=s.SEARCH_ANSWER_TIMEOUT_SECONDS, soft_category=soft,
            )
            spent += run_rag.cost(spy.calls)
            assert spent < 1.5, "비용 한도"
            by_id = {i.id: i for i in res.items}
            raw = (spy.raw or {}).get("recommendations", [])
            return {"id": q["id"], "search_star_rank": rank(res.items, q["star"]),
                    "rag_star_rank": rank([by_id[r.announcement_id] for r in res.recommendations], q["star"]),
                    "items": [key_of[i.id] for i in res.items], "recommended": [key_of[r.announcement_id] for r in res.recommendations],
                    "citations": sum(len(r["citations"]) for r in raw), "verified": sum(len(r.citations) for r in res.recommendations),
                    "not_found": res.not_found.value, "answered": res.answer is not None, "warnings": res.warnings}

        return fn

    def save(name: str, body: Any) -> None:
        (sm.DATA / f"08_{name}.json").write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

    runs: list[tuple[str, list, dict[str, list]]] = []
    for _ in range(3):
        tapes: dict[str, list] = {q["id"]: [] for q in old}
        await each(old, searcher(tapes, False, live=True))
        runs.append(("20", old, tapes))
    sm.TAPE.with_name("soft20.tape.json").write_text(json.dumps([t for *_, t in runs]), encoding="utf-8")
    runs.append(("100", sm.QUESTIONS, json.loads(sm.TAPE.read_text(encoding="utf-8"))))
    print(f"녹음 끝 ${spent:.4f}", flush=True)

    search: dict[str, dict[str, list]] = {"20": {a: [] for a in ARMS}, "100": {a: [] for a in ARMS}}
    for arm, bonus in ARMS.items():  # 상수를 바꿔 가며 재므로 방식끼리는 차례로 돌린다
        fuse.CATEGORY_BONUS = ARMS["on"] if bonus is None else bonus
        for name, qs, tapes in runs:
            search[name][arm].append(await each(qs, searcher(tapes, bonus is not None)))
    fuse.CATEGORY_BONUS = ARMS["on"]
    v3 = {r["id"]: r["top"] for r in json.loads((sm.DATA / "07_V3.json").read_text(encoding="utf-8"))}
    same = sum(v3[r["id"]] == r["top"] for r in search["100"]["off"][0])
    print("100문항 끔 = 07의 V3와 목록이 같은 문항", same, flush=True)
    save("search", search)

    rag: dict[str, dict[str, list]] = {"20": {"off": [], "on": []}, "100": {"off": [], "on": []}}
    for name, qs, tapes in runs:
        for arm in ("off", "on"):
            if (name, arm) != ("100", "off"):
                rag[name][arm].append(await each(qs, answerer(tapes, arm == "on")))
    save("RAG", rag)
    print(f"끝 ${spent:.4f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    asyncio.run(main())
