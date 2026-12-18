"""임시 계획서 실행기: 프로세스 안에서 동시 1개씩 차례로 실행한다.

계획서 작업은 공용 큐(analysis/queue.py, 분석 2·계획서 1)의 plan_queue에서 실행한다.
시작 복구(recover_plans)는 계획서 테이블을 보므로 여기 남긴다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from analysis.queue import plan_queue
from plans.repo import PlanStore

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


# 실제 실행은 공용 큐(analysis/queue.py, 계획서 동시 1)를 쓴다. 위 클래스는 같은 동작의 테스트용
local_runner = plan_queue


async def recover_plans(
    store: PlanStore, runner: LocalPlanRunner, task_for: Callable[[int], PlanTask]
) -> None:
    """서버 시작 시 복구 (TRD 9장): running → failed(server_restarted, 저장된 버전은 유지),
    queued → 다시 실행. 메모리 큐라 재시작하면 작업이 사라지기 때문이다."""
    for plan in await asyncio.to_thread(store.unfinished_plans):
        if plan["status"] == "running":
            await asyncio.to_thread(
                store.fail,
                plan["id"],
                "server_restarted",
                "서버가 다시 시작되어 작업이 멈췄습니다.",
            )
        else:
            await runner.enqueue(plan["id"], task_for(plan["id"]))


async def recover_on_startup() -> None:
    """main.py lifespan에서 부른다. DB에 닿지 못해도 서버 시작은 막지 않는다."""
    from plans.graph import run_plan_job
    from plans.repo import SupabasePlanStore
    from shared.db import get_db

    try:
        await recover_plans(
            SupabasePlanStore(get_db()), local_runner, lambda pid: lambda: run_plan_job(pid)
        )
    except Exception:
        logger.exception("계획서 시작 복구 실패")
