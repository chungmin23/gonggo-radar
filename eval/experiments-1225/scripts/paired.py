"""보강 측정: 녹음한 같은 해석을 여러 방식에 똑같이 넣어 비교한다 (LLM 흔들림이 차이에 섞이지 않음).

python paired.py <tape.json:회차수> ...   → data/paired.json
방식: old = 해석 키워드만(V2 방식), v3 = 원래 단어 기본, by_type = 문장형만 해석 키워드, skip = 짧은 질문 해석 생략
"""

from __future__ import annotations

import asyncio
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import common

ARMS = {"old": {}, "v3": {}, "by_type": {"keyword_base_by_type": True}, "skip": {"skip_interpret_short": True}}


async def measure(spec: str) -> dict[str, list]:
    common.setup()
    ev = common.load_scorer()
    import search.service as svc
    from shared.db import get_db

    db = get_db()
    questions = ev.load_questions()
    id_of = common.resolve_gold(ev, db, questions)
    original, keywords_v3 = ev.run_search, svc.search_keywords
    runs: dict[str, list] = {a: [] for a in ARMS}
    path, count = spec.rsplit(":", 1)
    tape = common.Tape(Path(path), True, fast=True)
    llm = common.TaggedLLM(None, "replay", tape)
    for n in range(1, int(count) + 1):
        tape.run = n
        for arm, flags in ARMS.items():
            svc.search_keywords = (lambda q, words, *_: words) if arm == "old" else keywords_v3
            types: list = []

            async def run_search(*a, **kw):  # noqa: ANN002, ANN003, ANN202
                res = await original(*a, **kw, **flags)  # noqa: B023
                types.append(res.interpreted.query_type)  # noqa: B023
                return res

            ev.run_search = run_search
            rows = await ev.run_once(ev.RecordingRepo(db), llm, questions, id_of)
            keep = ("id", "star_rank", "hit1", "hit3", "mrr_star", "ndcg10", "searched_keywords", "category_std", "region", "fallback")
            runs[arm].append(
                {"summary": ev.summarize(rows), "questions": [{k: r[k] for k in keep} | {"query_type": t} for r, t in zip(rows, types, strict=True)]}
            )
    return runs


def work(spec: str) -> dict[str, list]:
    return asyncio.run(measure(spec))


def main() -> None:
    common.setup()
    ev = common.load_scorer()
    with ProcessPoolExecutor(4) as pool:  # 녹음 파일마다 따로 돌려 시간을 줄인다
        parts = list(pool.map(work, sys.argv[1:]))
    runs = {a: [r for p in parts for r in p[a]] for a in ARMS}
    out = {a: {"aggregate": ev.aggregate([r["summary"] for r in rs]), "runs": rs} for a, rs in runs.items()}
    (common.DATA / "paired.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for a in ARMS:
        for t in ("all", "K", "S", "Q"):
            m = out[a]["aggregate"][t]
            print(a, t, *(f"{k}={m[k]['mean']:.3f}({m[k]['min']:.3f}~{m[k]['max']:.3f})" for k in ("hit1", "hit3", "mrr_star")))
        if a != "v3":
            d = [x["summary"]["all"]["mrr_star"] - y["summary"]["all"]["mrr_star"] for x, y in zip(runs[a], runs["v3"], strict=True)]
            print("  MRR★ 차이(v3 대비) 회차별", [round(x, 3) for x in d])


if __name__ == "__main__":
    main()
