"""한 버전을 20문항 × N회 채점한다 (실험 ①·④·⑤).

예) python run_version.py --code <worktree> --label V3 --tape-out v3.tape.json --out V3.json
    python run_version.py --label V6 --tape-in v3.tape.json --by-type --out V6.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import common


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--code", type=Path, default=common.REPO)
    p.add_argument("--label", required=True)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cache-scope", help="캐시를 켜고 이 이름으로만 저장·조회")
    p.add_argument("--hyde", action="store_true")
    p.add_argument("--skip-short", action="store_true")
    p.add_argument("--by-type", action="store_true")
    p.add_argument("--tape-out", type=Path)
    p.add_argument("--tape-in", type=Path)
    a = p.parse_args()

    common.setup(a.code)
    ev = common.load_scorer()
    import search.interpret as itp
    from llm.client import LLMClient
    from shared.db import get_db
    from shared.settings import get_settings

    assert Path(itp.__file__).is_relative_to(a.code), "다른 버전의 코드를 읽었다"
    s = get_settings()
    db = get_db()
    recorder = common.Recorder()
    tape = common.Tape(a.tape_in or a.tape_out, bool(a.tape_in)) if a.tape_in or a.tape_out else None
    llm = common.TaggedLLM(LLMClient(recorder=recorder), f"exp1225-{a.label}", tape)
    cache = None
    if a.cache_scope:
        # 캐시 열쇠에 프롬프트 버전이 들어가므로, 이름만 바꾸면 기존 행과 섞이지 않는다
        itp.PROMPT_VERSION = a.cache_scope
        cache = ev.LLMCache(ev.SupabaseCacheStore(db))

    flags = {}
    if a.hyde:
        assert s.SEARCH_HYDE, "SEARCH_HYDE=true로 실행해야 한다"
        flags["hyde_types"] = frozenset({"question"})  # search/router.py와 같은 값
    if a.skip_short:
        flags["skip_interpret_short"] = True
    if a.by_type:
        flags["keyword_base_by_type"] = True
    original, types_seen = ev.run_search, []

    async def run_search(repo, llm_, req, **kw):  # noqa: ANN001, ANN003, ANN202
        if not common.accepts(original, "cache"):
            kw.pop("cache", None)
        res = await original(repo, llm_, req, **kw, **flags)
        types_seen.append(res.interpreted.query_type)
        return res

    ev.run_search = run_search
    questions = ev.load_questions()
    id_of = common.resolve_gold(ev, db, questions)
    runs = []
    for n in range(1, a.runs + 1):
        if tape:
            tape.run = n
        types_seen.clear()
        before = len(recorder.rows)
        rows = await ev.run_once(ev.RecordingRepo(db), llm, questions, id_of, cache)
        for r, t in zip(rows, types_seen, strict=True):
            r["query_type"] = t
        runs.append(
            {"summary": ev.summarize(rows), "questions": rows, "calls": recorder.rows[before:]}
        )
        print(f"{a.label} {n}회차 끝", flush=True)
    if a.tape_out and tape:
        tape.save()
    agg = ev.aggregate([r["summary"] for r in runs])
    times = [q["elapsed_ms"] for r in runs for q in r["questions"]]
    out = {
        "meta": {
            "label": a.label,
            "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "runs": a.runs,
            "questions": len(questions),
            "announcements": db.table("announcements").select("id", count="exact").limit(1).execute().count,
            "timeout_seconds": itp.TIMEOUT_SECONDS,
            "cache_scope": a.cache_scope,
            "replayed": bool(a.tape_in),
            "flags": sorted(flags),
            "small_model": s.LLM_SMALL,
            "embedding_model": s.EMBEDDING_MODEL,
            "missing_gold": sorted({k for q in questions for g in q["gold"] for k in g.keys} - set(id_of)),
        },
        "time_ms": {"mean": sum(times) / len(times), "p95": common.percentile(times, 0.95)},
        "fallbacks": sum(q["fallback"] for r in runs for q in r["questions"]),
        "aggregate": agg,
        "runs": runs,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    m = agg["all"]
    print(
        a.label,
        *(f"{k}={m[k]['mean']:.3f}({m[k]['min']:.3f}~{m[k]['max']:.3f})" for k in ("hit1", "hit3", "mrr_star", "ndcg10", "recall10")),
        f"mean={out['time_ms']['mean']:.0f} p95={out['time_ms']['p95']} fallback={out['fallbacks']}",
    )


if __name__ == "__main__":
    asyncio.run(main())
