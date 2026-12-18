"""프로세스 안 작업 큐 (TRD 2-5·6-1, FR-ANA-17).

동시 실행 수는 코드 상수다: 분석 2, 계획서 1.
API 서버 1대·프로세스 1개 기준이라 메모리 큐로 충분하다. 재시작하면 사라지므로
시작 시 DB를 보고 복구한다 (`analysis/recovery.py`, `plans/runner.py`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

ANALYSIS_CONCURRENCY = 2
PLAN_CONCURRENCY = 1

Task = Callable[[], Awaitable[None]]


class WorkQueue:
    def __init__(self, name: str, concurrency: int):
        self.name = name
        self.concurrency = concurrency
        self._sem = asyncio.Semaphore(concurrency)
        self._running = 0
        self._waiting = 0
        self._tasks: set[asyncio.Task[None]] = set()

    async def enqueue(self, key: int, task: Task) -> int:
        """대기 순번을 돌려준다. 0 = 바로 실행, n = 앞에 n-1개가 기다리는 n번째."""
        position = max(0, self._running + self._waiting - self.concurrency + 1)
        self._waiting += 1

        async def run() -> None:
            async with self._sem:
                self._waiting -= 1
                self._running += 1
                try:
                    await task()
                except Exception:  # 작업 함수가 실패 상태를 남긴다. 큐는 계속 돈다
                    logger.exception("%s 작업 실패: id=%s", self.name, key)
                finally:
                    self._running -= 1

        t = asyncio.create_task(run())
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return position

    async def drain(self) -> None:
        """테스트용: 넣은 작업이 모두 끝날 때까지 기다린다."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks))


analysis_queue = WorkQueue("analysis", ANALYSIS_CONCURRENCY)
plan_queue = WorkQueue("plan", PLAN_CONCURRENCY)
