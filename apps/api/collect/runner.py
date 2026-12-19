"""수집 실행 1건 (TRD 4-1, FR-COL-01·07, NFR-COL-03·04·05). 수집 시작은 이 run_collect() 하나로만.

지금 범위: 원본 가져오기(fetcher) → 정규화 → 저장 → collect_runs 기록.
- 실제 API 페이지 순회는 collect/sources/.
- 중복 연결(dedup)·임베딩(embed)은 아직 없음 → embedded = 0.
- fetcher를 바꿔 끼울 수 있어서, 오프라인에서는 저장된 fixtures로 돌린다.

로컬 DB에 한 번 돌려 보기 (apps/api 에서, 로컬 Supabase가 켜져 있을 때):
    .venv/Scripts/python -m collect.runner                  # 실제 API 전체 (.env 의 DATA_GO_KR_KEY)
    .venv/Scripts/python -m collect.runner --max-pages 1    # 실제 API 출처별 1페이지(100건)만
    .venv/Scripts/python -m collect.runner --fixtures       # 저장된 응답 (오프라인)
"""

import json
import logging
import traceback
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
    result = {
        "status": status,
        "finished_at": datetime.now(UTC).isoformat(),
        "source_counts": {s: c.as_json() for s, c in counts.items()},
        "duplicates_linked": 0,  # dedup 미구현
        "embedded": 0,  # embed 미구현
        "anon_users_deleted": 0,  # MVP에서 건너뜀 (TRD 4-1 6)
        "error": error,
    }
    repo.finish_run(run_id, result)
    return {"run_id": run_id, **result}


def _main() -> None:
    import argparse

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
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 요청 주소에 serviceKey가 찍히지 않게
    try:
        if args.fixtures:
            out = run_collect(SupabaseRepo(get_db()), fixture_fetchers(), trigger="manual")
        else:
            with new_client() as http:
                fetchers = live_fetchers(http, get_settings().DATA_GO_KR_KEY, args.max_pages)
                out = run_collect(SupabaseRepo(get_db()), fetchers, trigger="manual")
    except RunAlreadyRunning:
        raise SystemExit("이미 실행 중인 수집이 있습니다 (collect_runs status=running).") from None
    print(json.dumps(out["source_counts"], ensure_ascii=False), out["status"])


if __name__ == "__main__":
    _main()
