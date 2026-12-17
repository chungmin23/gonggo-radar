"""계획서 1건의 생성 → 검사 → 평가 → 개선 흐름 (TRD 4-6 LangGraph, FR-PLN-03·08·09·16·17).

load → generate → code_check → evaluate → decide ⇄ improve → code_check …  → finalize

- 노드마다 결과를 DB에 바로 저장한다 (체크포인터 대신 DB가 상태 원본, TRD 2-7).
- 개선 버전은 채택하지 않는다 (adopted = false). 사용자가 비교 화면에서 고른다.
- 개선 종료: 미달 섹션 없음 / 2회 / 개선한 섹션의 점수 합이 오르지 않음.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from llm.client import CallContext
from plans.code_check import run_code_checks
from plans.evaluate import StructuredLLM, eval_cache_key, evaluate_section
from plans.facts import AllowedFacts, build_facts, to_needs_info
from plans.prompts import generate_messages, improve_messages
from plans.repo import PlanJob, PlanStore
from plans.scoring import is_below_bar
from schemas.analysis_v1 import TemplateSection
from schemas.plans import CodeCheck, NeedsInfo, SectionEvaluation, SectionScores, WriteOut

logger = logging.getLogger(__name__)

MAX_ITERATIONS = 2


@dataclass
class SectionState:
    """섹션별 최신 버전 (개선 중이면 미채택 후보)."""

    section: TemplateSection
    version: int
    text: str
    code_checks: list[CodeCheck] = field(default_factory=list)
    evaluation: SectionEvaluation | None = None
    scores: SectionScores | None = None

    @property
    def below_bar(self) -> bool:
        rubric = self.evaluation.rubric if self.evaluation else []
        return is_below_bar(rubric, self.code_checks)

    @property
    def rubric_total(self) -> float:
        return self.scores.rubric_total if self.scores else 0.0


class PlanState(TypedDict, total=False):
    plan_id: int
    job: PlanJob
    facts: AllowedFacts
    iteration: int
    sections: dict[str, SectionState]
    targets: list[str]  # 이번 회차에 검사·평가할 섹션
    previous_totals: dict[str, float]  # 개선 전 점수 (개선한 섹션만)
    needs_info: list[NeedsInfo]
    next: Literal["improve", "finalize"]


def build_graph(store: PlanStore, llm: StructuredLLM) -> Any:
    def ctx(state: PlanState) -> CallContext:
        return CallContext(prompt_version=state["job"].prompt_version, plan_id=state["plan_id"])

    async def step(state: PlanState, name: str, iteration: int = 0) -> None:
        await asyncio.to_thread(store.set_step, state["plan_id"], name, iteration)

    async def load(state: PlanState) -> PlanState:
        await step(state, "load")
        job = await asyncio.to_thread(store.load, state["plan_id"])
        facts = build_facts(
            company=job.company,
            plan_info=job.plan_info,
            inputs=job.inputs,
            announcement=job.announcement,
        )
        return {"job": job, "facts": facts, "iteration": 0, "sections": {}, "needs_info": []}

    async def write_section(
        state: PlanState, section: TemplateSection, prev: SectionState | None
    ) -> WriteOut:
        job = state["job"]
        if prev is None:
            purpose, messages = "plan_generate", generate_messages(section, state["facts"].data)
        else:
            rubric = prev.evaluation.rubric if prev.evaluation else []
            failed = [c for c in prev.code_checks if not c.ok]
            purpose = "plan_improve"
            messages = improve_messages(section, state["facts"].data, prev.text, rubric, failed)
        return await llm.chat_structured(
            purpose=purpose,
            model=job.models["generate"],
            messages=messages,
            response_model=WriteOut,
            ctx=ctx(state),
        )

    async def generate(state: PlanState) -> PlanState:
        await step(state, "generate")
        sections = state["job"].sections
        outs = await asyncio.gather(*(write_section(state, s, None) for s in sections))
        result: dict[str, SectionState] = {}
        needs = list(state["needs_info"])
        for s, out in zip(sections, outs, strict=True):
            await asyncio.to_thread(
                store.add_version,
                state["plan_id"],
                _version_row(s.key, 1, "generated", None, 0, out.text, adopted=True),
            )
            result[s.key] = SectionState(section=s, version=1, text=out.text)
            needs += to_needs_info(s.key, out.needs_info)
        return {"sections": result, "targets": list(result), "needs_info": needs}

    async def code_check(state: PlanState) -> PlanState:
        await step(state, "code_check", state["iteration"])
        for key in state["targets"]:
            sec = state["sections"][key]
            sec.code_checks = run_code_checks(sec.section, sec.text, state["facts"])
            await asyncio.to_thread(
                store.update_version,
                state["plan_id"],
                key,
                sec.version,
                {"code_checks": [c.model_dump() for c in sec.code_checks]},
            )
        return {}

    async def evaluate_one(state: PlanState, sec: SectionState) -> list[NeedsInfo]:
        model = state["job"].models["evaluate"]
        cache_key = eval_cache_key(sec.section, sec.text, model)
        cached = await asyncio.to_thread(store.cached_evaluation, state["plan_id"], cache_key)
        if cached is not None:
            sec.evaluation = SectionEvaluation.model_validate(cached["evaluation"])
            scores = cached.get("scores")
            sec.scores = SectionScores.model_validate(scores) if scores else None
        else:
            sec.evaluation, sec.scores = await evaluate_section(
                llm, model, sec.section, sec.text, ctx(state)
            )
        await asyncio.to_thread(
            store.update_version,
            state["plan_id"],
            sec.section.key,
            sec.version,
            {
                "evaluation": sec.evaluation.model_dump(),
                "scores": sec.scores.model_dump() if sec.scores else None,
                "eval_cache_key": cache_key,
                "evaluated_at": datetime.now(UTC).isoformat(),
            },
        )
        return sec.evaluation.needs_info

    async def evaluate(state: PlanState) -> PlanState:
        await step(state, "evaluate", state["iteration"])
        targets = [state["sections"][k] for k in state["targets"]]
        found = await asyncio.gather(*(evaluate_one(state, s) for s in targets))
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
        iteration = state["iteration"] + 1
        await step(state, "improve", iteration)
        below = [s for s in state["sections"].values() if s.below_bar]
        outs = await asyncio.gather(*(write_section(state, s.section, s) for s in below))
        sections = dict(state["sections"])
        previous: dict[str, float] = {}
        needs = list(state["needs_info"])
        for prev, out in zip(below, outs, strict=True):
            key = prev.section.key
            version = prev.version + 1
            await asyncio.to_thread(
                store.add_version,
                state["plan_id"],
                _version_row(key, version, "improved", prev.version, iteration, out.text),
            )
            previous[key] = prev.rubric_total
            sections[key] = SectionState(section=prev.section, version=version, text=out.text)
            needs += to_needs_info(key, out.needs_info)
        return {
            "iteration": iteration,
            "sections": sections,
            "targets": list(previous),
            "previous_totals": previous,
            "needs_info": needs,
        }

    async def finalize(state: PlanState) -> PlanState:
        await step(state, "finalize", state["iteration"])
        needs = list(state["needs_info"])
        for sec in state["sections"].values():
            needs += _number_evidence_needed(sec, state["iteration"])
        await asyncio.to_thread(
            store.finish, state["plan_id"], [n.model_dump() for n in _dedupe(needs)]
        )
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


def _version_row(
    key: str,
    version: int,
    source: str,
    parent: int | None,
    iteration: int,
    text: str,
    adopted: bool = False,
) -> dict[str, Any]:
    return {
        "section_key": key,
        "version": version,
        "source": source,
        "parent_version": parent,
        "iteration": iteration,
        "text": text,
        "char_count": len(text),
        "adopted": adopted,
    }


def _number_evidence_needed(sec: SectionState, iteration: int) -> list[NeedsInfo]:
    """개선을 거쳐도 근거 없는 숫자가 남으면 사용자에게 근거를 묻는다 (TC-PLN-04)."""
    if iteration == 0:
        return []
    for c in sec.code_checks:
        if c.check == "unknown_number" and not c.ok:
            numbers = ", ".join(n.text for n in c.numbers)
            return [
                NeedsInfo(
                    section_key=sec.section.key,
                    key="number_evidence",
                    label=f"근거가 필요한 수치: {numbers}",
                    reason="입력된 정보에 없는 수치입니다. 근거를 입력하거나 본문에서 빼 주세요.",
                    scope="plan",
                )
            ]
    return []


def _dedupe(needs: list[NeedsInfo]) -> list[NeedsInfo]:
    seen: set[tuple[str, str]] = set()
    result = []
    for n in needs:
        if (n.section_key, n.key) not in seen:
            seen.add((n.section_key, n.key))
            result.append(n)
    return result


async def run_plan(plan_id: int, *, store: PlanStore, llm: StructuredLLM) -> None:
    """작업 큐가 부르는 진입점. 실패하면 status = failed로 남긴다."""
    try:
        await build_graph(store, llm).ainvoke({"plan_id": plan_id})
    except Exception as e:
        logger.exception("계획서 생성 실패: plan_id=%s", plan_id)
        await asyncio.to_thread(store.fail, plan_id, "internal", str(e)[:500])


async def run_plan_job(plan_id: int) -> None:
    """analysis/queue.py(B)가 계획서 작업을 꺼내 부르는 함수 (동시 1)."""
    from llm.client import get_llm
    from plans.repo import SupabasePlanStore
    from shared.db import get_db

    await run_plan(plan_id, store=SupabasePlanStore(get_db()), llm=get_llm())
