"""섹션 단위 처리: 쓰기(생성·개선) → 코드 검증 → 평가 → 저장.

생성 그래프(graph.py)와 다시 평가·섹션 다시 쓰기 작업이 같은 처리를 쓴다.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from llm.client import CallContext
from plans.code_check import run_code_checks
from plans.evaluate import StructuredLLM, eval_cache_key, evaluate_section
from plans.facts import AllowedFacts, build_facts
from plans.prompts import generate_messages, improve_messages
from plans.repo import PlanJob, PlanStore
from plans.scoring import is_below_bar
from schemas.analysis_v1 import TemplateSection
from schemas.plans import CodeCheck, NeedsInfo, SectionEvaluation, SectionScores, WriteOut


@dataclass
class SectionState:
    """섹션의 한 버전과 그 검증·평가 결과."""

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

    @classmethod
    def from_row(cls, section: TemplateSection, row: dict[str, Any]) -> SectionState:
        ev, scores = row.get("evaluation"), row.get("scores")
        return cls(
            section=section,
            version=row["version"],
            text=row["text"],
            code_checks=[CodeCheck.model_validate(c) for c in row.get("code_checks") or []],
            evaluation=SectionEvaluation.model_validate(ev) if ev else None,
            scores=SectionScores.model_validate(scores) if scores else None,
        )


class SectionWorker:
    def __init__(self, store: PlanStore, llm: StructuredLLM, job: PlanJob):
        self.store, self.llm, self.job = store, llm, job
        self.facts: AllowedFacts = build_facts(
            company=job.company,
            plan_info=job.plan_info,
            inputs=job.inputs,
            announcement=job.announcement,
        )

    @property
    def plan_id(self) -> int:
        return self.job.plan_id

    def section(self, key: str) -> TemplateSection:
        return next(s for s in self.job.sections if s.key == key)

    def _ctx(self) -> CallContext:
        return CallContext(prompt_version=self.job.prompt_version, plan_id=self.plan_id)

    async def set_step(self, step: str, iteration: int) -> None:
        await asyncio.to_thread(self.store.set_step, self.plan_id, step, iteration)

    async def write(self, section: TemplateSection, prev: SectionState | None) -> WriteOut:
        """prev가 없으면 생성, 있으면 개선 (평가 피드백·검증 실패 반영)."""
        if prev is None:
            purpose = "plan_generate"
            messages = generate_messages(
                section, self.facts.data, self.job.sections, self.job.criteria
            )
        else:
            rubric = prev.evaluation.rubric if prev.evaluation else []
            failed = [c for c in prev.code_checks if not c.ok]
            purpose = "plan_improve"
            messages = improve_messages(
                section,
                self.facts.data,
                prev.text,
                rubric,
                failed,
                self.job.sections,
                self.job.criteria,
            )
        return await self.llm.chat_structured(
            purpose=purpose,
            model=self.job.models["generate"],
            messages=messages,
            response_model=WriteOut,
            ctx=self._ctx(),
        )

    async def save_new(
        self,
        section: TemplateSection,
        version: int,
        source: str,
        parent: int | None,
        iteration: int,
        text: str,
        adopted: bool = False,
    ) -> SectionState:
        row = {
            "section_key": section.key,
            "version": version,
            "source": source,
            "parent_version": parent,
            "iteration": iteration,
            "text": text,
            "char_count": len(text),
            "adopted": adopted,
        }
        await asyncio.to_thread(self.store.add_version, self.plan_id, row)
        return SectionState(section=section, version=version, text=text)

    async def check(self, sec: SectionState) -> None:
        sec.code_checks = run_code_checks(sec.section, sec.text, self.facts)
        await self._update(sec, {"code_checks": [c.model_dump() for c in sec.code_checks]})

    async def evaluate(self, sec: SectionState) -> list[NeedsInfo]:
        """같은 캐시 키의 평가가 있으면 LLM을 부르지 않는다 (TC-PLN-08)."""
        model = self.job.models["evaluate"]
        cache_key = eval_cache_key(sec.section, sec.text, model)
        cached = await asyncio.to_thread(self.store.cached_evaluation, self.plan_id, cache_key)
        if cached is not None:
            sec.evaluation = SectionEvaluation.model_validate(cached["evaluation"])
            scores = cached.get("scores")
            sec.scores = SectionScores.model_validate(scores) if scores else None
        else:
            sec.evaluation, sec.scores = await evaluate_section(
                self.llm, model, sec.section, sec.text, self._ctx()
            )
        await self._update(
            sec,
            {
                "evaluation": sec.evaluation.model_dump(),
                "scores": sec.scores.model_dump() if sec.scores else None,
                "eval_cache_key": cache_key,
                "evaluated_at": datetime.now(UTC).isoformat(),
            },
        )
        return sec.evaluation.needs_info

    async def _update(self, sec: SectionState, fields: dict[str, Any]) -> None:
        await asyncio.to_thread(
            self.store.update_version, self.plan_id, sec.section.key, sec.version, fields
        )


def number_evidence_needed(sec: SectionState) -> list[NeedsInfo]:
    """개선을 거쳐도 근거 없는 숫자가 남으면 사용자에게 근거를 묻는다 (TC-PLN-04)."""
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


def dedupe_needs(needs: list[NeedsInfo]) -> list[NeedsInfo]:
    seen: set[tuple[str, str]] = set()
    result = []
    for n in needs:
        if (n.section_key, n.key) not in seen:
            seen.add((n.section_key, n.key))
            result.append(n)
    return result
