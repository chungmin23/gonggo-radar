"""실험 ④(a): 첨부 분석·판정 의견·계획서의 실제 비용. 로컬 llm_calls에 기록이 없어 직접 돌려 잰다.

분석·판정·계획서 코드는 그대로 부르고, 저장만 메모리에 한다 (서비스 표는 바뀌지 않는다).
LLM 호출은 llm_calls에 기록된다 (prompt_version = exp1225-cost|…).

python feature_cost.py analysis   → data/cost_analysis.json (공고 7건 + 샘플 기업 2곳 판정)
python feature_cost.py plan 1 4   → data/cost_plan_<번호>.json (eval/plan/cases.json의 테스트)
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import sys
import time

import common

# eval/gold에 사람이 정답을 만든 공고 7건
TARGETS = ["128358", "128365", "128410", "128419", "128437", "128453", "128454"]


def recorder(rows: list[dict]):  # noqa: ANN201
    """없는 작업·계획서 번호로 외래키 오류가 나지 않게 번호는 비우고 기록한다."""
    from llm.client import supabase_recorder

    def record(rec) -> None:  # noqa: ANN001
        rec = dataclasses.replace(
            rec, prompt_version=f"exp1225-cost|{rec.prompt_version}", job_id=None, plan_id=None, user_id=None
        )
        rows.append({k: getattr(rec, k) for k in ("purpose", "model", "input_tokens", "output_tokens", "latency_ms", "status", "announcement_id")})
        supabase_recorder(rec)

    return record


async def analysis() -> None:
    import httpx
    from analysis.download import refetch_bizinfo_files
    from analysis.pipeline import PipelineDeps, run_job
    from eligibility.opinion import attach_opinions
    from eligibility.service import judge_code_only
    from llm.client import LLMClient
    from schemas.analysis_v1 import AnnouncementAnalysisRow
    from shared.db import get_db
    from shared.ksic import drop_invalid_sigungu
    from shared.settings import get_settings
    from tests.analysis_fakes import FakeAnalysisRepo

    s, db = get_settings(), get_db()
    companies = db.table("company_profiles").select("*").is_("owner_id", "null").order("id").execute().data

    class Opinions:  # 의견 캐시도 메모리에만
        def opinions(self, *_):  # noqa: ANN002, ANN202
            return {}

        def save_opinion(self, row):  # noqa: ANN001, ANN202
            pass

    async def one(http: httpx.AsyncClient, no: str) -> dict:
        ann = db.table("announcements").select("*").eq("source_id", f"PBLN_000000000{no}").execute().data[0]
        repo = FakeAnalysisRepo()
        repo.announcements[ann["id"]] = {k: v for k, v in ann.items() if k != "raw"}
        for f in db.table("announcement_files").select("*").eq("announcement_id", ann["id"]).is_("parent_file_id", "null").execute().data:
            repo.file_rows[f["id"]] = f | {"storage_path": None, "file_hash": None, "parse_status": "pending", "parsed_text": None, "doc_types": None}
        job = repo.add_job(ann["id"])
        calls: list[dict] = []

        async def refetch(source_id: str):  # noqa: ANN202
            return await refetch_bizinfo_files(http, s.DATA_GO_KR_KEY, source_id)

        started = time.perf_counter()
        await run_job(
            job["id"],
            PipelineDeps(repo, http, refetch, llm=LLMClient(recorder=recorder(calls)), model_small=s.LLM_SMALL, model_main=s.LLM_MAIN),
        )
        out = {
            "source_id": ann["source_id"],
            "title": ann["title"],
            "files": len(repo.file_rows),
            "status": repo.jobs[job["id"]]["status"],
            "error_code": repo.jobs[job["id"]]["error_code"],
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "calls": calls,
            "judgements": [],
        }
        saved = repo.analyses.get(ann["id"])
        if saved:
            row = AnnouncementAnalysisRow.model_validate(saved)
            for c in companies:
                ops: list[dict] = []
                tasks = []

                class Background:
                    def add_task(self, fn, *args):  # noqa: ANN001, ANN002, ANN202
                        tasks.append((fn, args))  # noqa: B023

                company = drop_invalid_sigungu(c)
                res = judge_code_only(row, ann, company, c["id"])
                t = time.perf_counter()
                await attach_opinions(
                    res, row, company, Opinions(), None, llm=LLMClient(recorder=recorder(ops)), model=s.LLM_SMALL, background=Background()
                )
                wait = int((time.perf_counter() - t) * 1000)
                for fn, args in tasks:
                    await fn(*args)
                out["judgements"].append({"company": c["name"], "overall": res.overall, "wait_ms": wait, "calls": ops})
        print(no, out["status"], out["error_code"], out["elapsed_ms"], "분석 호출", len(calls), "의견", [len(j["calls"]) for j in out["judgements"]], flush=True)
        return out

    sem = asyncio.Semaphore(2)  # 서비스와 같은 동시 분석 2건

    async def limited(http: httpx.AsyncClient, no: str) -> dict:
        async with sem:
            return await one(http, no)

    async with httpx.AsyncClient() as http:
        rows = await asyncio.gather(*(limited(http, n) for n in TARGETS))
    (common.DATA / "cost_analysis.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


async def plan(case_id: int) -> None:
    sys.path.insert(0, str(common.REPO / "eval"))
    import plan_eval as pe
    from llm.client import LLMClient
    from shared.settings import get_settings

    s = get_settings()
    case = next(c for c in json.loads(pe.CASES.read_text(encoding="utf-8"))["cases"] if c["id"] == case_id)
    calls: list[dict] = []
    store = pe.MemoryStore(job=pe._job(case, {"generate": s.LLM_MAIN, "evaluate": s.LLM_EVAL}))
    started = time.perf_counter()
    await pe.run_plan(pe.PLAN_ID, store=store, llm=LLMClient(recorder=recorder(calls)))
    m = pe.measure(case, store)
    out = {
        "case": case_id,
        "name": case["name"],
        "sections": m["sections"],
        "iterations": m["iterations"],
        "rubric": m["rubric"],
        "failed": m["failed"],
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
        "calls": calls,
    }
    (common.DATA / f"cost_plan_{case_id}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tok = {p: (sum(c["input_tokens"] for c in calls if c["purpose"] == p), sum(c["output_tokens"] for c in calls if c["purpose"] == p), sum(c["purpose"] == p for c in calls)) for p in {c["purpose"] for c in calls}}
    print({k: v for k, v in out.items() if k != "calls"}, tok, flush=True)


async def main() -> None:
    common.setup()
    if sys.argv[1] == "analysis":
        await analysis()
    else:
        await asyncio.gather(*(plan(int(n)) for n in sys.argv[2:]))


if __name__ == "__main__":
    asyncio.run(main())
