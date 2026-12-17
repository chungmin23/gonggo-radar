"""임시 실행기·시연용 LLM (B의 analysis/queue.py 전까지)."""

import asyncio

from plans.demo_llm import DemoLLM
from plans.graph import run_plan
from plans.runner import LocalPlanRunner
from schemas.analysis_v1 import BudgetRule, OfficialCriterionRef, TemplateSection
from tests.test_plan_graph import FakeStore


async def test_runs_one_at_a_time_in_order():
    runner = LocalPlanRunner()
    events: list[str] = []

    def task(name: str):
        async def run():
            events.append(f"start {name}")
            await asyncio.sleep(0.01)
            events.append(f"end {name}")

        return run

    positions = [await runner.enqueue(i, task(str(i))) for i in (1, 2, 3)]
    await runner.drain()
    assert positions == [0, 1, 2]
    assert events == ["start 1", "end 1", "start 2", "end 2", "start 3", "end 3"]


async def test_failing_task_does_not_stop_queue():
    runner = LocalPlanRunner()
    done: list[int] = []

    async def boom():
        raise RuntimeError("x")

    async def ok():
        done.append(1)

    await runner.enqueue(1, boom)
    await runner.enqueue(2, ok)
    await runner.drain()
    assert done == [1]


async def test_demo_llm_runs_whole_plan_without_unknown_numbers():
    sections = [
        TemplateSection(
            key="s1",
            title="문제 인식",
            max_chars=1500,
            official_criteria=[OfficialCriterionRef(id="c1", name="문제 인식", points=25)],
        ),
        TemplateSection(key="s2", title="실현 가능성", budget=BudgetRule(total_key="budget_total")),
        TemplateSection(key="s3", title="성장 전략"),
    ]
    store = FakeStore(sections=sections)
    store.job = store.job.__class__(
        **{
            **store.job.__dict__,
            "plan_info": {
                "item_name": "재고관리 SaaS",
                "budget_total": 50_000_000,
                "budget": [
                    {"item": "개발", "amount": 30_000_000},
                    {"item": "마케팅", "amount": 20_000_000},
                ],
            },
        }
    )
    await run_plan(57, store=store, llm=DemoLLM(delay=0))

    assert store.failed is None
    improved = [k for (k, v), row in store.versions.items() if row["source"] == "improved"]
    assert improved  # 개선 흐름이 화면에 보이도록 1회 개선
    for row in store.versions.values():
        checks = {c["check"]: c["ok"] for c in row["code_checks"]}
        assert checks["unknown_number"] and checks.get("budget_sum", True)
        assert row["scores"] is not None
    assert any(n["key"] == "target_market_evidence" for n in store.finished)


async def test_recover_marks_running_failed_and_requeues_queued():
    """재시작 복구 (TRD 9장): running → failed(server_restarted), queued → 다시 실행."""
    from plans.runner import recover_plans

    class Store:
        failed: list = []

        def unfinished_plans(self):
            return [{"id": 1, "status": "running"}, {"id": 2, "status": "queued"}]

        def fail(self, plan_id, code, error):
            self.failed.append((plan_id, code))

    ran: list[int] = []

    def task_for(pid):
        async def run():
            ran.append(pid)

        return run

    store, runner = Store(), LocalPlanRunner()
    await recover_plans(store, runner, task_for)
    await runner.drain()
    assert store.failed == [(1, "server_restarted")]
    assert ran == [2]
