"""계획서 1건의 생성 → 검사 → 평가 → 개선 흐름 (TRD 4-6 LangGraph, FR-PLN-03·08·09·16·17).

load → generate → code_check → evaluate → decide ⇄ improve → code_check …  → finalize

- 노드마다 결과를 DB에 바로 저장한다 (체크포인터 대신 DB가 상태 원본, TRD 2-7).
- 개선 버전은 채택하지 않는다 (adopted = false). 사용자가 비교 화면에서 고른다.
- 개선 종료: 미달 섹션 없음 / 2회 / 개선한 섹션의 점수 합이 오르지 않음.

결과 화면 이후의 다시 평가·섹션 다시 쓰기(API_SPEC 9-7·9-8)도 여기서 같은 섹션 처리로 실행한다.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from plans.evaluate import StructuredLLM
from plans.facts import to_needs_info
from plans.repo import PlanStore
from plans.worker import SectionState, SectionWorker, dedupe_needs, number_evidence_needed
from schemas.analysis_v1 import TemplateSection
from schemas.plans import NeedsInfo, WriteOut

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 2


class PlanState(TypedDict, total=False):
    plan_id: int
    worker: SectionWorker
    iteration: int
    sections: dict[str, SectionState]  # 섹션별 최신 버전 (개선 중이면 미채택 후보)
    targets: list[str]  # 이번 회차에 검사·평가할 섹션
    previous_totals: dict[str, float]  # 개선 전 점수 (개선한 섹션만)
    needs_info: list[NeedsInfo]
    next: Literal["improve", "finalize"]


def build_graph(store: PlanStore, llm: StructuredLLM) -> Any:
    async def load(state: PlanState) -> PlanState:
        await asyncio.to_thread(store.set_step, state["plan_id"], "load", 0)
        job = await asyncio.to_thread(store.load, state["plan_id"])
        worker = SectionWorker(store, llm, job)
        return {"worker": worker, "iteration": 0, "sections": {}, "needs_info": []}

    async def write_and_save(
        w: SectionWorker, section: TemplateSection, prev: SectionState | None, iteration: int
    ) -> tuple[SectionState, WriteOut] | None:
        """섹션 하나를 쓰고 바로 저장. 실패하면 그 섹션만 빠지고 나머지는 계속한다."""
        try:
            out = await w.write(section, prev)
            if prev is None:
                saved = await w.save_new(section, 1, "generated", None, 0, out.text, adopted=True)
            else:
                saved = await w.save_new(
                    section, prev.version + 1, "improved", prev.version, iteration, out.text
                )
            return saved, out
        except Exception:
            logger.exception("섹션 작성 실패: plan_id=%s section=%s", w.plan_id, section.key)
            return None

    async def generate(state: PlanState) -> PlanState:
        w = state["worker"]
        await w.set_step("generate", 0)
        done = await asyncio.gather(*(write_and_save(w, s, None, 0) for s in w.job.sections))
        written = [d for d in done if d is not None]
        if not written:
            raise RuntimeError("모든 섹션 생성에 실패했습니다")
        needs = list(state["needs_info"])
        for saved, out in written:
            needs += to_needs_info(saved.section.key, out.needs_info)
        result = {saved.section.key: saved for saved, _ in written}
        return {"sections": result, "targets": list(result), "needs_info": needs}

    async def code_check(state: PlanState) -> PlanState:
        w = state["worker"]
        await w.set_step("code_check", state["iteration"])
        for key in state["targets"]:
            await w.check(state["sections"][key])
        return {}

    async def evaluate(state: PlanState) -> PlanState:
        w = state["worker"]
        await w.set_step("evaluate", state["iteration"])
        targets = [state["sections"][k] for k in state["targets"]]

        async def evaluate_one(sec: SectionState) -> list[NeedsInfo]:
            # 평가 실패 섹션은 '미평가'로 남기고(다시 평가 가능) 나머지는 계속한다
            try:
                return await w.evaluate(sec)
            except Exception:
                logger.exception(
                    "섹션 평가 실패: plan_id=%s section=%s", w.plan_id, sec.section.key
                )
                return []

        found = await asyncio.gather(*(evaluate_one(s) for s in targets))
        return {"needs_info": [*state["needs_info"], *(n for ns in found for n in ns)]}

    def decide(state: PlanState) -> PlanState:
        below = [s for s in state["sections"].values() if s.below_bar]
        if not below or state["iteration"] >= MAX_ITERATIONS:
            return {"next": "finalize"}
        previous = state.get("previous_totals") or {}
        if previous:
            gain = sum(state["sections"][k].rubric_total for k in previous) - sum(previous.values())
            if gain <= 0:
                return {"next": "finalize"}
        return {"next": "improve"}

    async def improve(state: PlanState) -> PlanState:
        w = state["worker"]
        iteration = state["iteration"] + 1
        await w.set_step("improve", iteration)
        below = [s for s in state["sections"].values() if s.below_bar]
        done = await asyncio.gather(*(write_and_save(w, s.section, s, iteration) for s in below))
        sections = dict(state["sections"])
        previous: dict[str, float] = {}
        written = [r for r in done if r is not None]
        # 다시 쓴 섹션은 이전 버전의 질문을 버리고 새 버전의 질문만 둔다
        # (평가 질문은 다음 evaluate가 더함). 회차마다 비슷한 질문이 key만 바뀌어
        # 쌓이지 않게 (eval plan-v4-style: 계획서 1건 32~89개)
        rewritten = {saved.section.key for saved, _ in written}
        needs = [n for n in state["needs_info"] if n.section_key not in rewritten]
        for prev, result in zip(below, done, strict=True):
            if result is None:  # 개선 실패: 이전 버전과 그 질문을 그대로 둔다
                continue
            saved, out = result
            key = prev.section.key
            sections[key] = saved
            previous[key] = prev.rubric_total
            needs += to_needs_info(key, out.needs_info)
        return {
            "iteration": iteration,
            "sections": sections,
            "targets": list(previous),
            "previous_totals": previous,
            "needs_info": needs,
        }

    async def finalize(state: PlanState) -> PlanState:
        w = state["worker"]
        await w.set_step("finalize", state["iteration"])
        needs = list(state["needs_info"])
        if state["iteration"] > 0:
            for sec in state["sections"].values():
                needs += number_evidence_needed(sec)
        await _finish(store, state["plan_id"], needs)
        return {"needs_info": needs}

    graph = StateGraph(PlanState)
    for name, node in [
        ("load", load),
        ("generate", generate),
        ("code_check", code_check),
        ("evaluate", evaluate),
        ("decide", decide),
        ("improve", improve),
        ("finalize", finalize),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "load")
    graph.add_edge("load", "generate")
    graph.add_edge("generate", "code_check")
    graph.add_edge("code_check", "evaluate")
    graph.add_edge("evaluate", "decide")
    graph.add_conditional_edges("decide", lambda s: s["next"], ["improve", "finalize"])
    graph.add_edge("improve", "code_check")
    graph.add_edge("finalize", END)
    return graph.compile()


async def run_plan(plan_id: int, *, store: PlanStore, llm: StructuredLLM) -> None:
    """작업 큐가 부르는 진입점. 실패하면 status = failed로 남긴다."""
    try:
        await build_graph(store, llm).ainvoke({"plan_id": plan_id})
    except Exception as e:
        await _fail(store, plan_id, e)


# ---- 결과 화면 이후 작업 (API_SPEC 9-7·9-8) ----


async def run_reevaluate(
    plan_id: int, section_keys: list[str], *, store: PlanStore, llm: StructuredLLM
) -> None:
    """채택 버전에 코드 검증 + 평가 (캐시 적용). 새 버전은 만들지 않는다."""
    try:
        job = await asyncio.to_thread(store.load, plan_id)
        w = SectionWorker(store, llm, job)
        await w.set_step("evaluate", job.iteration)
        needs = _current_needs(w)
        for key in section_keys:
            sec, _ = await _load_adopted(w, key)
            await w.check(sec)
            needs += await w.evaluate(sec)
        await _finish(store, plan_id, needs)
    except Exception as e:
        await _fail(store, plan_id, e)


async def run_rewrite(plan_id: int, key: str, *, store: PlanStore, llm: StructuredLLM) -> None:
    """추가 정보를 반영해 채택 버전을 1회 개선 → 검증 → 평가. 결과는 미채택 후보."""
    try:
        job = await asyncio.to_thread(store.load, plan_id)
        w = SectionWorker(store, llm, job)
        await w.set_step("improve", job.iteration)
        base, last = await _load_adopted(w, key)
        out = await w.write(base.section, base)
        new = await w.save_new(
            base.section, last + 1, "improved", base.version, job.iteration, out.text
        )
        await w.set_step("code_check", job.iteration)
        await w.check(new)
        await w.set_step("evaluate", job.iteration)
        found = await w.evaluate(new)
        # 이 섹션의 질문은 새로 계산한다 (답한 질문은 사라진다)
        needs = [n for n in _current_needs(w) if n.section_key != key]
        needs += to_needs_info(key, out.needs_info) + found + number_evidence_needed(new)
        await _finish(store, plan_id, needs)
    except Exception as e:
        await _fail(store, plan_id, e)


async def _load_adopted(w: SectionWorker, key: str) -> tuple[SectionState, int]:
    """채택 버전과 그 섹션의 마지막 버전 번호."""
    rows = await asyncio.to_thread(w.store.section_rows, w.plan_id, key)
    adopted = next(r for r in rows if r["adopted"])
    return SectionState.from_row(w.section(key), adopted), max(r["version"] for r in rows)


def _current_needs(w: SectionWorker) -> list[NeedsInfo]:
    return [NeedsInfo.model_validate(n) for n in w.job.needs_info]


async def _finish(store: PlanStore, plan_id: int, needs: list[NeedsInfo]) -> None:
    await asyncio.to_thread(store.finish, plan_id, [n.model_dump() for n in dedupe_needs(needs)])


async def _fail(store: PlanStore, plan_id: int, e: Exception) -> None:
    logger.error("계획서 작업 실패: plan_id=%s", plan_id, exc_info=e)
    await asyncio.to_thread(store.fail, plan_id, "internal", str(e)[:500])


# ---- 큐 진입점: analysis/queue.py(B)가 계획서 작업을 꺼내 부른다 (동시 1) ----


def _default_deps() -> tuple[PlanStore, StructuredLLM]:
    from llm.client import get_llm
    from plans.demo_llm import DemoLLM
    from plans.repo import SupabasePlanStore
    from shared.db import get_db
    from shared.settings import get_settings

    llm: StructuredLLM = DemoLLM() if get_settings().PLAN_DEMO_LLM else get_llm()
    return SupabasePlanStore(get_db()), llm


async def run_plan_job(plan_id: int) -> None:
    store, llm = _default_deps()
    await run_plan(plan_id, store=store, llm=llm)


async def run_reevaluate_job(plan_id: int, section_keys: list[str]) -> None:
    store, llm = _default_deps()
    await run_reevaluate(plan_id, section_keys, store=store, llm=llm)


async def run_rewrite_job(plan_id: int, section_key: str) -> None:
    store, llm = _default_deps()
    await run_rewrite(plan_id, section_key, store=store, llm=llm)
