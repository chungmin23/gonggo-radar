"""서버 시작 시 분석 작업 복구 (FR-ANA-17, TRD 9장, TC-ANA-11).

메모리 큐는 재시작하면 사라진다: running → failed(server_restarted), queued → 다시 큐에 넣는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from analysis.pipeline import now_iso
from analysis.repo import AnalysisRepo

logger = logging.getLogger(__name__)


async def recover_analysis(repo: AnalysisRepo, start: Callable[[int], Awaitable[int]]) -> None:
    for job in await asyncio.to_thread(repo.unfinished_jobs):
        if job["status"] == "running":
            await asyncio.to_thread(
                repo.update_job,
                job["id"],
                {
                    "status": "failed",
                    "error_code": "server_restarted",
                    "error": "서버가 다시 시작되어 작업이 멈췄습니다. 다시 요청해 주세요.",
                    "finished_at": now_iso(),
                },
            )
        else:
            await start(job["id"])


async def recover_on_startup() -> None:
    """main.py lifespan에서 부른다. DB에 닿지 못해도 서버 시작은 막지 않는다."""
    from analysis.pipeline import start_job
    from analysis.repo import SupabaseAnalysisRepo
    from shared.db import get_db

    try:
        await recover_analysis(SupabaseAnalysisRepo(get_db()), start_job)
    except Exception:
        logger.exception("분석 작업 시작 복구 실패")
