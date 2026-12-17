"""임시 계획서 실행기: 프로세스 안에서 동시 1개씩 차례로 실행한다.

TODO(B): analysis/queue.py(공용 큐, 분석 2·계획서 1)가 생기면 이 파일을 지우고 router의
get_plan_enqueuer를 그 큐로 바꾼다. 이 실행기는 서버 재시작 복구(TRD 9장)를 하지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

PlanTask = Callable[[], Awaitable[None]]


class LocalPlanRunner:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()  # 계획서 동시 1 (TRD 6-1)
        self._waiting = 0
        self._tasks: set[asyncio.Task[None]] = set()

    async def enqueue(self, plan_id: int, task: PlanTask) -> int:
        """대기 순번(0 = 바로 실행)을 돌려준다."""
        position = self._waiting
        self._waiting += 1

        async def run() -> None:
            async with self._lock:
                self._waiting -= 1
                try:
                    await task()
                except Exception:  # 작업 함수가 실패 상태를 남긴다. 큐는 계속 돈다
                    logger.exception("계획서 작업 실패: plan_id=%s", plan_id)

        t = asyncio.create_task(run())
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return position

    async def drain(self) -> None:
        """테스트용: 넣은 작업이 모두 끝날 때까지 기다린다."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks))


local_runner = LocalPlanRunner()
