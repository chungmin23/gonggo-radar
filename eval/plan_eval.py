# ruff: noqa: E501  (사용법·보고서 마크다운 템플릿 줄은 길이 제한 제외)
"""계획서 생성·평가·개선 Eval: 테스트 5개 → 통과/실패 표 (SERVICE_PLAN 9-2, NFR-PLN-02, eval/plan/README.md).

사용법 (저장소 루트에서):
    apps/api/.venv/Scripts/python eval/plan_eval.py --demo              # 가짜 LLM, 비용 없음 (흐름만 확인)
    apps/api/.venv/Scripts/python eval/plan_eval.py --label plan-v2     # 실제 OpenAI (apps/api/.env 필요)
    apps/api/.venv/Scripts/python eval/plan_eval.py --case 3 --label plan-v2

DB를 쓰지 않는다. 계획서 그래프(plans/graph.py)를 메모리 저장소로 그대로 돌리고,
LLM 호출 비용도 llm_calls 대신 메모리에 모은다. 결과는 eval/plan/results/<label>.md 에 저장.
각 섹션의 '최종 버전' = 마지막으로 만든 버전 (개선본이 있으면 개선본. '개선본 모두 쓰기'와 같음).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

from llm.client import LLMCallRecord, LLMClient  # noqa: E402
from plans.demo_llm import DemoLLM  # noqa: E402
from plans.graph import run_plan  # noqa: E402
from plans.prompts import PROMPT_VERSION  # noqa: E402
from plans.repo import PlanJob  # noqa: E402
from plans.templates.psst import PSST  # noqa: E402
from schemas.analysis_v1 import TemplateSection  # noqa: E402

CASES = ROOT / "eval" / "plan" / "cases.json"
RESULTS = ROOT / "eval" / "plan" / "results"
PLAN_ID = 1


@dataclass
class MemoryStore:
    """PlanStore를 메모리로 (tests/test_plan_graph.py의 FakeStore와 같은 동작)."""

    job: PlanJob
    versions: dict[tuple[str, int], dict] = field(default_factory=dict)
    iteration: int = 0
    needs_info: list[dict] | None = None
    failed: tuple[str, str] | None = None

    def load(self, plan_id):
        return self.job

    def set_step(self, plan_id, step, iteration):
        self.iteration = max(self.iteration, iteration)

    def add_version(self, plan_id, row):
        self.versions[(row["section_key"], row["version"])] = dict(row)

    def update_version(self, plan_id, section_key, version, fields):
        self.versions[(section_key, version)].update(fields)

    def cached_evaluation(self, plan_id, cache_key):
        return next(
            (v for v in self.versions.values() if v.get("eval_cache_key") == cache_key),
            None,
        )

    def section_rows(self, plan_id, section_key):
        return sorted(
            (v for (k, _), v in self.versions.items() if k == section_key),
            key=lambda r: r["version"],
        )

    def unfinished_plans(self):
        return []

    def finish(self, plan_id, needs_info):
        self.needs_info = needs_info

    def fail(self, plan_id, error_code, error):
        self.failed = (error_code, error)


def _sections(case: dict) -> list[TemplateSection]:
    if case.get("template") == "psst":
        return list(PSST)
    return [TemplateSection.model_validate(s) for s in case["sections"]]


def _job(case: dict, models: dict[str, str]) -> PlanJob:
    sections = _sections(case)
    # 공고 평가표 = 섹션에 연결된 평가 항목 모음 (실제 서비스는 분석의 evaluation_criteria)
    criteria = {
        c.id: {
            "id": c.id,
            "name": c.name,
            "points": c.points,
            "description": None,
            "stage": None,
        }
        for s in sections
        for c in s.official_criteria
    }
    return PlanJob(
        plan_id=PLAN_ID,
        sections=sections,
        criteria=list(criteria.values()),
        models=models,
        company=case["company"],
        plan_info=case["plan_info"],
        inputs=case.get("inputs", {}),
        announcement=case.get("announcement", {}),
        prompt_version=PROMPT_VERSION,
    )


def _final(store: MemoryStore) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    for (key, version), row in store.versions.items():
        if key not in latest or version > latest[key]["version"]:
            latest[key] = row
    return latest


def _checks(rows: list[dict], name: str) -> list[dict]:
    return [c for r in rows for c in r.get("code_checks") or [] if c["check"] == name]


def measure(case: dict, store: MemoryStore) -> dict[str, Any]:
    final = _final(store)
    rows = list(final.values())
    scored = [r["scores"] for r in rows if r.get("scores")]
    rubric = (
        round(sum(s["rubric_total"] for s in scored) / len(scored), 1)
        if scored
        else None
    )
    off = [s for s in scored if s.get("official_max")]
    official_pct = (
        round(
            sum(s["official_total"] for s in off)
            / sum(s["official_max"] for s in off)
            * 100,
            1,
        )
        if off
        else None
    )
    unknown = [
        n["text"]
        for c in _checks(rows, "unknown_number")
        for n in c.get("numbers") or []
    ]
    return {
        "sections": f"{len(final)}/{len(_sections(case))}",
        "all_sections": len(final) == len(_sections(case)),
        "rubric": rubric,
        "official_pct": official_pct,
        "unknown": unknown,
        "budget_ok": all(c["ok"] for c in _checks(rows, "budget_sum"))
        if _checks(rows, "budget_sum")
        else None,
        "blind_ok": all(c["ok"] for c in _checks(rows, "blind"))
        if _checks(rows, "blind")
        else None,
        "needs": len(store.needs_info or []),
        "iterations": store.iteration,
        "failed": store.failed,
    }


def judge(expect: dict, m: dict) -> list[str]:
    """통과하지 못한 이유 목록 (빈 목록 = 통과)."""
    why = []
    if m["failed"]:
        return [f"생성 실패: {m['failed'][1]}"]
    if expect.get("all_sections") and not m["all_sections"]:
        why.append(f"섹션 {m['sections']}만 생성")
    if "min_rubric_pct" in expect and (m["rubric"] or 0) < expect["min_rubric_pct"]:
        why.append(f"글 품질 {m['rubric']} < {expect['min_rubric_pct']}")
    if expect.get("no_unknown_number") and m["unknown"]:
        why.append(f"근거 없는 숫자: {', '.join(m['unknown'])}")
    if expect.get("asks_for_info") and m["needs"] == 0:
        why.append("추가 정보 질문 없음")
    if expect.get("budget_sum_ok") and m["budget_ok"] is not True:
        why.append(
            "사업비 합계 불일치" if m["budget_ok"] is False else "사업비 검사 없음"
        )
    if expect.get("blind_ok") and m["blind_ok"] is not True:
        why.append(
            "기업명·대표자명 노출" if m["blind_ok"] is False else "블라인드 검사 없음"
        )
    if (
        "min_official_pct" in expect
        and (m["official_pct"] or 0) < expect["min_official_pct"]
    ):
        why.append(f"공식 점수 {m['official_pct']}% < {expect['min_official_pct']}%")
    return why


def _result_text(m: dict) -> str:
    parts = [f"섹션 {m['sections']}", f"개선 {m['iterations']}회"]
    if m["rubric"] is not None:
        parts.append(f"글 품질 {m['rubric']}")
    if m["official_pct"] is not None:
        parts.append(f"공식 {m['official_pct']}%")
    parts.append(f"근거 없는 숫자 {len(m['unknown'])}개")
    parts.append(f"추가 질문 {m['needs']}개")
    return " · ".join(parts)


async def run(
    cases: list[dict], demo: bool
) -> tuple[list[tuple[dict, dict, list[str]]], list[LLMCallRecord], dict]:
    records: list[LLMCallRecord] = []
    if demo:
        llm: Any = DemoLLM(delay=0)
        models = {"generate": "demo", "evaluate": "demo"}
    else:
        from shared.settings import get_settings

        s = get_settings()
        llm = LLMClient(recorder=records.append)
        models = {"generate": s.LLM_MAIN, "evaluate": s.LLM_EVAL}
    out = []
    for case in cases:
        store = MemoryStore(job=_job(case, models))
        await run_plan(PLAN_ID, store=store, llm=llm)
        m = measure(case, store)
        out.append((case, m, judge(case["expect"], m)))
        print(
            f"  {case['id']}. {case['name']}: {'통과' if not out[-1][2] else '실패'}",
            flush=True,
        )
    return out, records, models


def report(
    label: str, results, records: list[LLMCallRecord], models: dict, demo: bool
) -> str:
    passed = sum(1 for _, _, why in results if not why)
    cost = sum((r.cost_usd for r in records), Decimal(0))
    lines = [
        f"# 계획서 Eval · {label}",
        "",
        f"- 실행: {datetime.now():%Y-%m-%d %H:%M} · 프롬프트 `{PROMPT_VERSION}` · 모델 작성 `{models['generate']}` / 평가 `{models['evaluate']}`"
        + (" · **가짜 LLM(흐름 확인용, 점수 의미 없음)**" if demo else ""),
        f"- LLM 호출 {len(records)}회 · 추정 비용 ${cost:.4f}"
        if not demo
        else "- LLM 호출 없음 (가짜 LLM)",
        "",
        "| 번호 | 테스트 | 실제 결과 | 통과 / 실패 | 실패했다면 왜? |",
        "|---|---|---|---|---|",
    ]
    for case, m, why in results:
        lines.append(
            f"| {case['id']} | {case['name']} ({case['goal']}) | {_result_text(m)} | {'통과' if not why else '실패'} | {'; '.join(why)} |"
        )
    lines += ["", f"**통과한 개수: {passed} / {len(results)}**", ""]
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--demo", action="store_true", help="가짜 LLM으로 흐름만 확인 (비용 없음)"
    )
    p.add_argument(
        "--case", type=int, action="append", help="이 번호만 실행 (여러 번 가능)"
    )
    p.add_argument(
        "--label", default=None, help="결과 파일 이름 (예: plan-v2, before-budget-fix)"
    )
    args = p.parse_args()

    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    label = args.label or ("demo" if args.demo else PROMPT_VERSION)
    print(
        f"계획서 Eval {len(cases)}개 실행 ({'가짜 LLM' if args.demo else '실제 OpenAI'})"
    )
    results, records, models = asyncio.run(run(cases, args.demo))
    text = report(label, results, records, models, args.demo)
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{label}.md"
    path.write_text(text, encoding="utf-8")
    print(f"\n{text}\n→ {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
