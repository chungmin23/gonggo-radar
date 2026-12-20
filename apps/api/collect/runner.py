"""수집 실행 1건 (TRD 4-1, FR-COL-01·07, NFR-COL-03·04·05). 수집 시작은 이 run_collect() 하나로만.

순서: 원본 가져오기(fetcher) → 정규화 → 저장 → 중복 연결(dedup) → 임베딩(embed) → collect_runs 기록.
- 실제 API 페이지 순회는 collect/sources/.
- fetcher를 바꿔 끼울 수 있어서, 오프라인에서는 저장된 fixtures로 돌린다.
- 임베딩은 embedder를 넘길 때만 돈다 (테스트는 가짜, CLI는 OpenAI). 없으면 embedded = 0.
- 중복 연결·임베딩이 실패해도 공고 저장은 그대로 두고, 오류만 기록한다 (다음 실행에서 다시 대상).

로컬 DB에 한 번 돌려 보기 (apps/api 에서, 로컬 Supabase가 켜져 있을 때):
    .venv/Scripts/python -m collect.runner                  # 실제 API 전체 (.env 의 DATA_GO_KR_KEY)
    .venv/Scripts/python -m collect.runner --max-pages 1    # 실제 API 출처별 1페이지(100건)만
    .venv/Scripts/python -m collect.runner --fixtures       # 저장된 응답 (오프라인)
    .venv/Scripts/python -m collect.runner --no-embed       # 임베딩 건너뜀 (OpenAI 호출 없음)
    .venv/Scripts/python -m collect.runner --only-post      # 수집 없이 중복 연결·임베딩만
"""

import asyncio
import json
import logging
import time
import traceback
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from collect.dedup import link_duplicates
from collect.embed import Embedder, embed_pending
from collect.normalize import normalize_bizinfo, normalize_kstartup
from collect.store import CollectRepo, RunAlreadyRunning, SourceCount, save

log = logging.getLogger(__name__)

Fetcher = Callable[[], Iterable[dict[str, Any]]]
NORMALIZERS = {"bizinfo": normalize_bizinfo, "kstartup": normalize_kstartup}
FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def fixture_fetchers(directory: Path = FIXTURES) -> dict[str, Fetcher]:
    """저장된 실제 응답(tests/fixtures/*-response.json)을 원본으로 쓰는 fetcher."""

    def bizinfo():
        data = json.loads((directory / "bizinfo-response.json").read_text(encoding="utf-8"))
        return data["response"]["body"]["items"]["item"]

    def kstartup():
        data = json.loads((directory / "kstartup-response.json").read_text(encoding="utf-8"))
        return data["data"]

    return {"bizinfo": bizinfo, "kstartup": kstartup}


def collect_source(repo: CollectRepo, source: str, fetch: Fetcher, now: datetime) -> SourceCount:
    count = SourceCount()
    try:
        items = list(fetch())
    except Exception as e:  # 출처 하나 실패해도 다른 출처는 계속 (NFR-COL-03)
        count.error = f"{type(e).__name__}: {e}"[:500]
        log.warning("수집 실패 source=%s: %s", source, count.error)
        return count
    count.fetched = len(items)
    for item in items:
        try:
            a = NORMALIZERS[source](item)
        except Exception as e:  # 정규화 실패는 그 공고만 건너뜀 (TRD 9장)
            count.skipped += 1
            count.skipped_ids.append(str(item.get("pblancId") or item.get("pbanc_sn")))
            log.warning("정규화 실패 source=%s: %s", source, e)
            continue
        outcome = save(repo, a, now)
        setattr(count, outcome, getattr(count, outcome) + 1)
    return count


def run_collect(
    repo: CollectRepo,
    fetchers: dict[str, Fetcher],
    trigger: str = "manual",
    now: datetime | None = None,
    embedder: Embedder | None = None,
    embedding_model: str = "text-embedding-3-small",
) -> dict[str, Any]:
    """실행 1건. 이미 실행 중이면 RunAlreadyRunning (수동 API는 409로 바꿔 응답)."""
    now = now or datetime.now(UTC)
    run_id = repo.start_run(trigger)
    counts: dict[str, SourceCount] = {}
    status, error = "done", None
    try:
        for source, fetch in fetchers.items():
            counts[source] = collect_source(repo, source, fetch, now)
        if counts and all(c.error for c in counts.values()):
            status, error = "failed", "모든 출처 수집 실패"
    except Exception:
        status, error = "failed", traceback.format_exc(limit=3)[-1000:]
        log.exception("수집 실행 실패 run_id=%s", run_id)
    post = post_steps(repo, embedder, embedding_model) if status == "done" else {}
    if post.get("error"):
        error = post["error"]
    result = {
        "status": status,
        "finished_at": datetime.now(UTC).isoformat(),
        "source_counts": {s: c.as_json() for s, c in counts.items()},
        "duplicates_linked": post.get("duplicates_linked", 0),
        "embedded": post.get("embedded", 0),
        "anon_users_deleted": 0,  # MVP에서 건너뜀 (TRD 4-1 6)
        "error": error,
    }
    repo.finish_run(run_id, result)
    # dedup·embed는 보고용 상세 (DB에는 건수만 기록)
    return {"run_id": run_id, **result, "dedup": post.get("dedup"), "embed": post.get("embed")}


def post_steps(repo: Any, embedder: Embedder | None, embedding_model: str) -> dict[str, Any]:
    """4단계 중복 연결 → 5단계 임베딩. 단계마다 독립 (한쪽 실패해도 다른 쪽은 진행)."""
    out: dict[str, Any] = {"duplicates_linked": 0, "embedded": 0}
    errors = []
    try:
        d = link_duplicates(repo)
        out["duplicates_linked"] = len(d.linked)
        out["dedup"] = d
    except Exception as e:
        errors.append(f"dedup: {type(e).__name__}: {e}"[:300])
        log.exception("중복 연결 실패")
    if embedder is not None:
        try:
            r = asyncio.run(embed_pending(repo, embedder, embedding_model))
            out["embedded"] = r.embedded
            out["embed"] = r
            if r.failed_ids:
                errors.append(f"embed: {len(r.failed_ids)}건 실패 (다음 실행에서 다시)")
        except Exception as e:
            errors.append(f"embed: {type(e).__name__}: {e}"[:300])
            log.exception("임베딩 실패")
    if errors:
        out["error"] = "; ".join(errors)
    return out


def _main() -> None:
    import argparse

    from collect.embed import openai_embedder
    from collect.sources import live_fetchers, new_client
    from collect.store import SupabaseRepo
    from shared.db import get_db
    from shared.settings import get_settings

    ap = argparse.ArgumentParser(description="수집 실행 (실제 API 또는 저장된 응답)")
    ap.add_argument("--fixtures", action="store_true", help="저장된 응답으로 실행 (오프라인)")
    ap.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="실제 API 출처별 최대 페이지 수 (1페이지 = 100건)",
    )
    ap.add_argument("--no-embed", action="store_true", help="임베딩 건너뜀 (OpenAI 호출 없음)")
    ap.add_argument("--only-post", action="store_true", help="수집 없이 중복 연결·임베딩만")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 요청 주소에 serviceKey가 찍히지 않게
    s = get_settings()
    model = s.EMBEDDING_MODEL
    embedder = None if args.no_embed else openai_embedder(model)
    repo = SupabaseRepo(get_db())
    started = time.perf_counter()
    try:
        if args.only_post:
            out = run_collect(repo, {}, "manual", embedder=embedder, embedding_model=model)
        elif args.fixtures:
            out = run_collect(
                repo, fixture_fetchers(), "manual", embedder=embedder, embedding_model=model
            )
        else:
            with new_client() as http:
                fetchers = live_fetchers(http, s.DATA_GO_KR_KEY, args.max_pages)
                out = run_collect(
                    repo, fetchers, "manual", embedder=embedder, embedding_model=model
                )
    except RunAlreadyRunning:
        raise SystemExit("이미 실행 중인 수집이 있습니다 (collect_runs status=running).") from None
    print(json.dumps(out["source_counts"], ensure_ascii=False), out["status"])
    e = out["embed"]
    print(
        f"duplicates_linked={out['duplicates_linked']} embedded={out['embedded']}"
        f" embed_targets={e.targets if e else '-'} failed={len(e.failed_ids) if e else '-'}"
        f" seconds={time.perf_counter() - started:.1f} error={out['error']}"
    )


if __name__ == "__main__":
    _main()
