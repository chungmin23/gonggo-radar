"""검색 Eval (NFR-SRC-03): eval/search-questions.md 20문항 → ★ 기준 순위 지표.

로컬 DB(수집·임베딩이 끝난 상태)와 실제 OpenAI(질문 해석·질문 임베딩)로 돌린다. 1회 약 $0.01 이하.
    cd apps/api && .venv/Scripts/python -m scripts.search_eval --timeout 5 --runs 3

옵션
- --runs N      같은 프로세스에서 N번 돌려 평균과 범위(최소~최대)를 낸다.
- --timeout 초  질문 해석 제한 시간을 바꿔 잰다 (안 쓰면 코드 기본값).
- --cache       질문 해석을 저장해 다시 쓴다. 기본은 --no-cache (서비스 기본값과 같음).
- --out 파일    결과를 json으로 저장한다 (문항별 순위·상위 10건 포함).

정답 읽기 (정답 칸)
- ★ = 베스트 초이스. 가장 먼저 나와야 할 공고 1건. 없으면 첫 번째 정답을 ★로 보고 경고한다.
- ` = `로 이은 것은 같은 공고 묶음 = 정답 1개.
  둘 중 하나만 나와도 찾은 것이고, 둘 다 나와도 한 번만 센다.
- 정답이 검색 결과 대표 행이거나 그 행의 duplicates에 있으면 나온 것으로 본다.
- DB에 없는 정답(수집 시점 차이)은 빼고 따로 보고한다. ★가 없으면 그 문항은 ★ 지표에서 뺀다.

지표 (모두 상위 10건, 문항 평균. 전체와 유형별 K 키워드 / S 문장 / Q 질문)
- Hit@1   ★가 1위인 문항의 비율
- Hit@3   ★가 3위 안인 문항의 비율
- MRR★    ★ 순위의 역수 (1위 1, 2위 0.5, 10위 밖 0)
- nDCG@10 (보조) ★ 2점, 다른 정답 1점을 순위가 내려갈수록 깎아 더한 뒤,
          가장 좋은 순서일 때의 점수로 나눈 값
- Recall@10 (참고) 상위 10건에 든 정답의 비율
- MRR     (참고) 아무 정답이나 처음 나온 순위의 역수

측정 조건: open_only=false, 필터는 질문 해석이 뽑은 값만 (eval 문서 머리말).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import search.interpret
from llm.client import get_llm
from schemas.search import SearchFilters, SearchRequest
from search.cache import LLMCache, SupabaseCacheStore
from search.service import SupabaseSearchRepo, run_search
from shared.db import get_db
from shared.settings import get_settings

QUESTIONS = Path(__file__).resolve().parents[3] / "eval" / "search-questions.md"
ROW = re.compile(r"^\| ([KSQ]\d) \| ([AB]) \| (.+?) \| (.+?) \| (.+) \|$")
CODE = r"`(?:bizinfo|kstartup):[A-Za-z0-9_]+`"
GROUP = re.compile(rf"★?\s*{CODE}(?:\s*=\s*★?\s*{CODE})*")
GOLD = re.compile(r"`((?:bizinfo|kstartup):[A-Za-z0-9_]+)`")

TOP = 10
TYPES = {"all": "전체", "K": "키워드", "S": "문장", "Q": "질문"}
METRICS = {
    "hit1": "Hit@1",
    "hit3": "Hit@3",
    "mrr_star": "MRR★",
    "ndcg10": "nDCG@10",
    "recall10": "Recall@10",
    "mrr": "MRR",
}


@dataclass
class Gold:
    keys: set[str]  # 같은 공고 묶음 (보통 1개)
    star: bool = False


def parse_gold(cell: str) -> tuple[list[Gold], bool]:
    """정답 칸 → (정답 묶음 목록, ★가 표시돼 있었는지). ★는 항상 1개만 남긴다."""
    golds = [Gold(set(GOLD.findall(m)), "★" in m) for m in GROUP.findall(cell)]
    stars = [g for g in golds if g.star]
    for g in stars[1:]:
        g.star = False
    if golds and not stars:
        golds[0].star = True
    return golds, len(stars) == 1


def load_questions(path: Path = QUESTIONS) -> list[dict[str, Any]]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line.strip())
        if m:
            qid, _company, query, _filters, cell = m.groups()
            golds, marked = parse_gold(cell)
            if golds and not marked:
                print(f"경고: {qid}의 ★가 1개가 아님 → 첫 번째 것을 ★로 봄", file=sys.stderr)
            out.append({"id": qid, "query": query.strip(), "gold": golds})
    return out


def rank_of(results: list[set[str]], keys: set[str], k: int = TOP) -> int | None:
    """results: 순위별로 대표 행 + duplicates의 source:source_id 집합."""
    return next((i for i, r in enumerate(results[:k], 1) if r & keys), None)


def score(results: list[set[str]], golds: list[Gold], k: int = TOP) -> dict[str, Any]:
    """문항 하나의 지표. ★가 DB에 없어 golds에 없으면 ★ 지표는 None."""
    ranked = [(rank_of(results, g.keys, k), 2 if g.star else 1) for g in golds]
    found = [(r, gain) for r, gain in ranked if r]
    first = min((r for r, _ in found), default=None)
    ideal = sorted((gain for _, gain in ranked), reverse=True)[:k]
    best = sum(gain / math.log2(i + 1) for i, gain in enumerate(ideal, 1))
    out: dict[str, Any] = {
        "star_rank": None,
        "first_rank": first,
        "hit1": None,
        "hit3": None,
        "mrr_star": None,
        "ndcg10": sum(gain / math.log2(r + 1) for r, gain in found) / best if best else 0.0,
        "recall10": len(found) / len(golds) if golds else 0.0,
        "mrr": 1 / first if first else 0.0,
    }
    if any(g.star for g in golds):
        star = next(r for r, gain in ranked if gain == 2)
        out |= {
            "star_rank": star,
            "hit1": float(star == 1),
            "hit3": float(star is not None and star <= 3),
            "mrr_star": 1 / star if star else 0.0,
        }
    return out


def summarize(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """문항별 지표 → {유형: {지표: 평균}}. 값이 없는(None) 문항은 그 지표에서 뺀다."""
    out: dict[str, dict[str, float]] = {}
    for t in TYPES:
        part = [r for r in rows if t == "all" or r["id"].startswith(t)]
        out[t] = {}
        for m in METRICS:
            vals = [r[m] for r in part if r[m] is not None]
            out[t][m] = sum(vals) / len(vals) if vals else 0.0
    return out


def aggregate(summaries: list[dict[str, dict[str, float]]]) -> dict[str, dict[str, Any]]:
    """회차별 요약 → 평균·최소·최대."""
    return {
        t: {
            m: {
                "mean": sum(v) / len(v),
                "min": min(v),
                "max": max(v),
            }
            for m in METRICS
            for v in [[s[t][m] for s in summaries]]
        }
        for t in TYPES
    }


class RecordingRepo(SupabaseSearchRepo):
    """검색이 받은 키워드·의미 후보 목록을 남겨 ★의 순위를 볼 수 있게 한다."""

    def __init__(self, db: Any):
        super().__init__(db)
        self.reset()

    def reset(self) -> None:
        self.searched: list[str] = []
        self.keyword_ids: list[int] = []
        self.vector_ids: list[int] = []

    def keyword(self, keywords: list[str], f: SearchFilters, n: int) -> list[int]:
        self.searched = keywords
        self.keyword_ids = super().keyword(keywords, f, n)
        return self.keyword_ids

    def vector(self, embedding: list[float], model: str, f: SearchFilters, n: int) -> list[int]:
        self.vector_ids = super().vector(embedding, model, f, n)
        return self.vector_ids


def _index(ids: list[int], wanted: set[int]) -> int | None:
    return next((i for i, x in enumerate(ids, 1) if x in wanted), None)


async def run_once(
    repo: RecordingRepo,
    llm: Any,
    questions: list[dict[str, Any]],
    id_of: dict[str, int],
    cache: LLMCache | None = None,
) -> list[dict[str, Any]]:
    s = get_settings()
    rows = []
    for q in questions:
        golds = [
            Gold(keys, g.star) for g in q["gold"] if (keys := {k for k in g.keys if k in id_of})
        ]
        req = SearchRequest(query=q["query"], filters=SearchFilters(open_only=False), limit=TOP)
        repo.reset()
        started = time.perf_counter()
        res = await run_search(
            repo,
            llm,
            req,
            small_model=s.LLM_SMALL,
            embedding_model=s.EMBEDDING_MODEL,
            soft_category=s.SEARCH_SOFT_CATEGORY,
            cache=cache,
        )
        elapsed = int((time.perf_counter() - started) * 1000)
        ids = [i.id for i in res.items] + [d.id for i in res.items for d in i.duplicates]
        data = (
            repo.db.table("announcements")
            .select("id,source,source_id")
            .in_("id", ids)
            .execute()
            .data
        )
        key_of = {r["id"]: f"{r['source']}:{r['source_id']}" for r in data}
        results = [{key_of[i.id]} | {key_of[d.id] for d in i.duplicates} for i in res.items]
        star_ids = {id_of[k] for g in golds if g.star for k in g.keys}
        it = res.interpreted
        assert it is not None
        rows.append(
            {
                "id": q["id"],
                "query": q["query"],
                **score(results, golds),
                "star_keyword_rank": _index(repo.keyword_ids, star_ids),
                "star_vector_rank": _index(repo.vector_ids, star_ids),
                "keywords": it.keywords,
                "searched_keywords": repo.searched,
                "fallback": it.fallback,
                "region": it.filters.region,
                "category_std": it.filters.category_std,
                "elapsed_ms": elapsed,
                "top": [
                    {
                        "key": key_of[i.id],
                        "title": i.title,
                        "keyword_rank": i.match.keyword_rank if i.match else None,
                        "vector_rank": i.match.vector_rank if i.match else None,
                    }
                    for i in res.items
                ],
            }
        )
    return rows


def print_run(rows: list[dict[str, Any]]) -> None:
    print("| # | 질문 | ★ 순위 | 첫 정답 순위 | 해석 키워드 | 대체 | 적용된 필터 | ★ 키워드/의미 |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        f = ", ".join([*(r["region"] or []), *(r["category_std"] or [])]) or "—"
        print(
            f"| {r['id']} | {r['query']} | {r['star_rank'] or '-'} | {r['first_rank'] or '-'} "
            f"| {', '.join(r['keywords'])} | {'예' if r['fallback'] else ''} | {f} "
            f"| {r['star_keyword_rank'] or '-'}/{r['star_vector_rank'] or '-'} |"
        )


def print_aggregate(agg: dict[str, dict[str, Any]]) -> None:
    print("| 유형 | " + " | ".join(METRICS.values()) + " |")
    print("|---" * (len(METRICS) + 1) + "|")
    for t, name in TYPES.items():
        cells = [f"{v['mean']:.3f} ({v['min']:.3f}~{v['max']:.3f})" for v in agg[t].values()]
        print(f"| {name} | " + " | ".join(cells) + " |")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="검색 Eval")
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--timeout", type=float, default=None)
    p.add_argument("--cache", action=argparse.BooleanOptionalAction, default=False)
    p.add_argument("--out", type=Path, default=None)
    return p.parse_args(argv)


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    args = parse_args()
    if args.timeout is not None:
        search.interpret.TIMEOUT_SECONDS = args.timeout
    db = get_db()
    repo = RecordingRepo(db)
    llm = get_llm()
    cache = LLMCache(SupabaseCacheStore(db)) if args.cache else None
    questions = load_questions()
    all_gold = sorted({k for q in questions for g in q["gold"] for k in g.keys})
    id_of: dict[str, int] = {}
    for g in all_gold:
        src, sid = g.split(":", 1)
        rows = db.table("announcements").select("id").eq("source", src).eq("source_id", sid)
        data = rows.execute().data
        if data:
            id_of[g] = data[0]["id"]
    missing = [g for g in all_gold if g not in id_of]
    count = db.table("announcements").select("id", count="exact").limit(1).execute().count

    runs = []
    for n in range(1, args.runs + 1):
        rows = await run_once(repo, llm, questions, id_of, cache)
        runs.append({"summary": summarize(rows), "questions": rows})
        print(f"\n### {n}회차\n")
        print_run(rows)
    agg = aggregate([r["summary"] for r in runs])
    print(f"\n### 평균 (범위), {args.runs}회, 문항 {len(questions)}개, 공고 {count}건\n")
    print_aggregate(agg)
    print(f"\nDB에 없는 정답 {len(missing)}개: {', '.join(missing) or '없음'}")

    if args.out:
        s = get_settings()
        meta = {
            "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "announcements": count,
            "runs": args.runs,
            "timeout_seconds": search.interpret.TIMEOUT_SECONDS,
            "cache": cache is not None,
            "small_model": s.LLM_SMALL,
            "embedding_model": s.EMBEDDING_MODEL,
            "prompt_version": search.interpret.PROMPT_VERSION,
            "missing_gold": missing,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        body = json.dumps(
            {"meta": meta, "aggregate": agg, "runs": runs}, ensure_ascii=False, indent=1
        )
        args.out.write_text(body + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
