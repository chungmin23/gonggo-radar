"""실험 ②: 키워드만 / 뜻(벡터)만 / 둘을 합침. V3에서 녹음한 해석·임베딩을 셋에 똑같이 넣는다.

python components.py <v3.tape.json>            → data/components.json
python components.py <v3x1.json> 3 components_x1  → 보강 측정 (녹음 파일별)
python components.py --example  → data/io_example.json (실제 LLM 1회 호출)
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import common


async def compare(tape_path: Path, count: int = 3, name: str = "components") -> None:
    common.setup()
    ev = common.load_scorer()
    from schemas.search import SearchFilters
    from search.fuse import group_duplicates, rrf
    from search.interpret import interpret, search_keywords
    from search.service import CANDIDATES, build_items, escape_like, merge_filters, today_kst
    from shared.db import get_db
    from shared.settings import get_settings

    s, db = get_settings(), get_db()
    repo = ev.SupabaseSearchRepo(db)
    tape = common.Tape(tape_path, True, fast=True)
    llm = common.TaggedLLM(None, "replay", tape)
    questions = ev.load_questions()
    id_of = common.resolve_gold(ev, db, questions)
    key_of = {
        r["id"]: f"{r['source']}:{r['source_id']}"
        for start in (0, 1000)
        for r in db.table("announcements").select("id,source,source_id").order("id").range(start, start + 999).execute().data
    }
    runs: dict[str, list] = {"keyword": [], "vector": [], "both": []}
    for n in range(1, count + 1):
        tape.run = n
        rows: dict[str, list] = {k: [] for k in runs}
        for q in questions:
            query = q["query"]
            golds = [ev.Gold(ks, g.star) for g in q["gold"] if (ks := {k for k in g.keys if k in id_of})]
            it = await interpret(llm, s.LLM_SMALL, query)
            vec = (await llm.embed(purpose="search_embed", model=s.EMBEDDING_MODEL, inputs=[query]))[0]
            f = merge_filters(SearchFilters(open_only=False), it)
            words = [escape_like(k) for k in search_keywords(query, it.keywords)]
            kw = repo.keyword(words, f, CANDIDATES)
            ve = repo.vector(vec, s.EMBEDDING_MODEL, f, CANDIDATES)
            for arm, (a, b) in {"keyword": (kw, []), "vector": ([], ve), "both": (kw, ve)}.items():
                fused = rrf(a, b)
                dup = {r["id"]: r.get("duplicate_of") for r in repo.rows([x.id for x in fused])}
                ids = [g.id for g in group_duplicates(fused, dup)[: ev.TOP]]
                items = build_items(repo, ids, today_kst())
                res = [{key_of[i.id]} | {key_of[d.id] for d in i.duplicates} for i in items]
                rows[arm].append(
                    {"id": q["id"], "query": query, "query_type": it.query_type, **ev.score(res, golds), "top": [key_of[i] for i in ids]}
                )
        for arm in runs:
            runs[arm].append({"summary": ev.summarize(rows[arm]), "questions": rows[arm]})
    out = {arm: {"aggregate": ev.aggregate([r["summary"] for r in rs]), "runs": rs} for arm, rs in runs.items()}
    if name != "components":  # 보강 측정(녹음 파일별)은 회차 자료만 남긴다
        (common.DATA / f"{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return
    v3 = json.loads((common.DATA / "V3.json").read_text(encoding="utf-8"))
    same = sum(
        [t["key"] for t in a["top"]] == b["top"]
        for ra, rb in zip(v3["runs"], runs["both"], strict=True)
        for a, b in zip(ra["questions"], rb["questions"], strict=True)
    )
    out["check"] = {"both_equals_V3_top10": f"{same}/60"}
    (common.DATA / "components.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("합친 방식이 V3 결과와 같은 문항:", out["check"])
    for arm in runs:
        for t in ("all", "K", "S", "Q"):
            m = out[arm]["aggregate"][t]
            print(arm, t, *(f"{k}={m[k]['mean']:.3f}" for k in ("hit1", "hit3", "mrr_star", "ndcg10", "recall10")))


async def example() -> None:
    common.setup()
    ev = common.load_scorer()
    from llm.client import LLMClient
    from schemas.search import SearchRequest
    from search.service import run_search
    from shared.db import get_db
    from shared.settings import get_settings

    s, db = get_settings(), get_db()
    company = db.table("company_profiles").select("id,name,region").eq("name", "A사").execute().data[0]
    repo = ev.RecordingRepo(db)
    rec = common.Recorder()
    req = SearchRequest(query="경북 경주 청년 창업", company_id=company["id"], limit=10)
    res = await run_search(
        repo,
        common.TaggedLLM(LLMClient(recorder=rec), "exp1225-example"),
        req,
        small_model=s.LLM_SMALL,
        embedding_model=s.EMBEDDING_MODEL,
        company_region=company["region"],
        with_precheck=True,
    )

    def names(ids: list[int]) -> list[dict]:
        rows = {r["id"]: r for r in repo.rows(ids)}
        return [{k: rows[i][k] for k in ("id", "source", "title", "organization", "region", "apply_end")} for i in ids]

    out = {
        "input": {"query": req.query, "filters": req.filters.model_dump(mode="json"), "company": {"name": company["name"], "region": company["region"]}},
        "interpreted": res.interpreted.model_dump(mode="json"),
        "searched_keywords": repo.searched,
        "keyword_count": len(repo.keyword_ids),
        "vector_count": len(repo.vector_ids),
        "keyword_top5": names(repo.keyword_ids[:5]),
        "vector_top5": names(repo.vector_ids[:5]),
        "output_top10": [i.model_dump(mode="json", exclude={"detail_url"}) for i in res.items],
        "calls": rec.rows,
    }
    for i in out["output_top10"]:
        for d in i["duplicates"]:
            d.pop("detail_url", None)
    (common.DATA / "io_example.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    asyncio.run(example() if "--example" in sys.argv else compare(Path(sys.argv[1]), *((int(sys.argv[2]), sys.argv[3]) if len(sys.argv) > 3 else ())))
