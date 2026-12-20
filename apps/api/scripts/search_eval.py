"""검색 Eval (NFR-SRC-03): eval/search-questions.md 20문항 → Recall@10, MRR.

로컬 DB(수집·임베딩이 끝난 상태)와 실제 OpenAI(질문 해석·질문 임베딩)로 돌린다. 1회 약 $0.01 이하.
    cd apps/api && .venv/Scripts/python -m scripts.search_eval

- 측정 조건: open_only=false, 필터는 질문 해석이 뽑은 값만 (eval 문서 머리말).
- 정답 후보(`source:source_id`)가 검색 결과 대표 행이거나 그 행의 duplicates에 있으면
  맞힌 것으로 센다.
- Recall@10 = 상위 10건에 든 정답 후보 수 / DB에 있는 정답 후보 수 (문항 평균).
- MRR = 첫 정답 후보 순위의 역수 (상위 10건 밖이면 0, 문항 평균).
- DB에 없는 정답 후보(수집 시점 차이)는 분모에서 빼고 따로 보고한다.
"""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from typing import Any

from llm.client import get_llm
from schemas.search import SearchFilters, SearchRequest
from search.service import SupabaseSearchRepo, run_search
from shared.db import get_db
from shared.settings import get_settings

QUESTIONS = Path(__file__).resolve().parents[3] / "eval" / "search-questions.md"
ROW = re.compile(r"^\| ([KSQ]\d) \| ([AB]) \| (.+?) \| (.+?) \| (.+) \|$")
GOLD = re.compile(r"`((?:bizinfo|kstartup):[A-Za-z0-9_]+)`")


def load_questions(path: Path = QUESTIONS) -> list[dict[str, Any]]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line.strip())
        if m:
            qid, company, query, _filters, gold = m.groups()
            out.append({"id": qid, "query": query.strip(), "gold": GOLD.findall(gold)})
    return out


def score(result_keys: list[set[str]], gold: list[str], k: int = 10) -> tuple[float, float]:
    """result_keys: 순위별로 대표 행 + duplicates의 source:source_id 집합."""
    top = result_keys[:k]
    found = {g for g in gold if any(g in keys for keys in top)}
    recall = len(found) / len(gold) if gold else 0.0
    rr = next((1 / i for i, keys in enumerate(top, 1) if keys & set(gold)), 0.0)
    return recall, rr


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    if "--timeout" in sys.argv:
        import search.interpret

        search.interpret.TIMEOUT_SECONDS = float(sys.argv[sys.argv.index("--timeout") + 1])
    s = get_settings()
    db = get_db()
    repo = SupabaseSearchRepo(db)
    llm = get_llm()
    questions = load_questions()
    all_gold = sorted({g for q in questions for g in q["gold"]})
    key_of: dict[int, str] = {}
    id_of: dict[str, int] = {}
    for g in all_gold:
        src, sid = g.split(":", 1)
        rows = db.table("announcements").select("id").eq("source", src).eq("source_id", sid)
        data = rows.execute().data
        if data:
            id_of[g] = data[0]["id"]
            key_of[data[0]["id"]] = g
    missing = [g for g in all_gold if g not in id_of]

    recalls, rrs = [], []
    print("| # | 질문 | 해석 키워드 | 대체 | Recall@10 | RR | 첫 정답 순위 |")
    print("|---|---|---|---|---|---|---|")
    for q in questions:
        gold = [g for g in q["gold"] if g in id_of]
        req = SearchRequest(query=q["query"], filters=SearchFilters(open_only=False), limit=10)
        res = await run_search(
            repo, llm, req, small_model=s.LLM_SMALL, embedding_model=s.EMBEDDING_MODEL
        )
        keys = []
        for it in res.items:
            ks = {key_of.get(it.id, f"id:{it.id}")} | {key_of.get(d.id, "") for d in it.duplicates}
            keys.append(ks)
        if not gold:
            print(f"| {q['id']} | {q['query']} | — | — | (정답 없음) | — | — |")
            continue
        r, rr = score(keys, gold)
        recalls.append(r)
        rrs.append(rr)
        first = next((i for i, k in enumerate(keys, 1) if k & set(gold)), None)
        kw = ", ".join(res.interpreted.keywords) if res.interpreted else ""
        fb = "예" if res.interpreted and res.interpreted.fallback else ""
        print(f"| {q['id']} | {q['query']} | {kw} | {fb} | {r:.2f} | {rr:.2f} | {first or '-'} |")
    n = len(recalls)
    print(f"\n문항 {n}개: Recall@10 = {sum(recalls) / n:.3f}, MRR = {sum(rrs) / n:.3f}")
    print(f"DB에 없는 정답 후보 {len(missing)}개: {', '.join(missing) or '없음'}")


if __name__ == "__main__":
    asyncio.run(main())
