# ruff: noqa: E501
"""페르소나별 추천 공고: 검색 → 첨부 분석 → 자격 판정. 켜져 있는 로컬 API 서버를 HTTP로만 부른다.

    cd apps/api
    python ../../eval/persona-1224/run.py search    # data/search.json, data/picked.json
    python ../../eval/persona-1224/run.py analyze   # data/analysis.json (페르소나당 새 분석 최대 10건)
    python ../../eval/persona-1224/run.py judge     # data/eligibility.json

비용은 시작 시각(data/started.json) 이후 llm_calls 합계로 재고, 3달러에 가까워지면 멈춘다.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "apps" / "api"))
from shared.settings import get_settings  # noqa: E402  (익명 로그인 키를 앱 설정으로만 읽는다)

API = "http://127.0.0.1:8000"
DATA = HERE / "data"
COMPANY = {"A": 1, "B": 2}
MAX_ANALYSES = 10
STOP_USD = 2.8  # 한도 3달러
CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.]+|\b0\d{1,2}[-). ]+\d{3,4}[-. ]\d{4}\b|\b1\d{3}-\d{4}\b"
)


def psql(sql: str) -> str:
    return (
        subprocess.run(
            ["docker", "exec", "-i", "supabase_db_gonggo-radar", "psql", "-U", "postgres", "-At"],
            input=sql.encode(),
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )


def load(name: str) -> Any:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def save(name: str, body: Any) -> None:
    text = CONTACT.sub("(연락처 지움)", json.dumps(body, ensure_ascii=False, indent=1))
    (DATA / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")


def spent() -> float:
    return float(
        psql(
            f"select coalesce(sum(cost_usd),0) from llm_calls where created_at >= '{load('started')['at']}'"
        )
    )


def questions() -> list[tuple[str, str, str]]:
    rows = re.findall(
        r"^\| ([AB]\d) \| (\S+) \| (.+?) \|$", (HERE / "질문.md").read_text(encoding="utf-8"), re.M
    )
    assert len(rows) == 12
    return rows


def login() -> dict[str, str]:
    s = get_settings()
    assert s.SUPABASE_URL.startswith(("http://127.0.0.1", "http://localhost")), "로컬 DB가 아님"
    r = httpx.post(
        f"{s.SUPABASE_URL}/auth/v1/signup",
        headers={"apikey": s.SUPABASE_SERVICE_ROLE_KEY},
        json={"data": {}},
    )
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["access_token"]}


async def search(c: httpx.AsyncClient) -> None:
    if not (DATA / "started.json").exists():
        save("started", {"at": psql("select now()")})
    gate = asyncio.Semaphore(4)

    async def one(qid: str, kind: str, text: str) -> dict[str, Any]:
        body = {"query": text, "company_id": COMPANY[qid[0]], "filters": {"open_only": True}}
        async with gate:
            s = (await c.post("/v1/search", json=body | {"limit": 10})).raise_for_status().json()
            a = (await c.post("/v1/search/answer", json=body)).raise_for_status().json()
        keep = (
            "id",
            "source",
            "title",
            "organization",
            "category_std",
            "region",
            "apply_end",
            "apply_period_text",
            "detail_url",
            "analysis_supported",
            "precheck",
            "duplicates",
        )
        meta = {i["id"]: {k: i.get(k) for k in keep} for i in [*a["items"], *s["items"]]}
        return {
            "qid": qid,
            "type": kind,
            "query": text,
            "filters": s["interpreted"]["filters"],
            "fallback": s["interpreted"]["fallback"],
            "top10": [i["id"] for i in s["items"]],
            "answer": a["answer"],
            "not_found": a["not_found"],
            "warnings": s["warnings"] + a["warnings"],
            "recommended": [
                {
                    "id": r["announcement_id"],
                    "rank": r["rank"],
                    "reason": r["reason"],
                    "grounded": r["grounded"],
                }
                for r in a["recommendations"]
            ],
            "meta": meta,
        }

    out = await asyncio.gather(*(one(*q) for q in questions()))
    save("search", out)
    picked: dict[str, list] = {}
    for p in COMPANY:
        cand: dict[int, dict[str, Any]] = {}
        for r in (r for r in out if r["qid"][0] == p):
            for i, m in r["meta"].items():
                cand.setdefault(int(i), m | {"found": [], "rag": [], "best_rank": 99})
            for n, i in enumerate(r["top10"], 1):
                cand[i]["found"].append(f"{r['qid']}({n}위)")
                cand[i]["best_rank"] = min(cand[i]["best_rank"], n)
            for x in r["recommended"]:
                cand[x["id"]]["rag"].append(f"{r['qid']}({x['rank']}순위)")
        rows = [v for v in cand.values() if v["found"] or v["rag"]]
        # RAG 추천 먼저, 그다음 검색 순위. 같으면 더 많은 질문에서 나온 것 먼저
        picked[p] = sorted(rows, key=lambda v: (not v["rag"], v["best_rank"], -len(v["found"])))
    # 검색 응답에는 원문 주소가 없어 공고 표에서 채운다
    ids = ",".join(str(v["id"]) for rows in picked.values() for v in rows)
    urls = dict(
        line.split("|", 1)
        for line in psql(
            f"select id, detail_url from announcements where id in ({ids})"
        ).splitlines()
    )
    for rows in picked.values():
        for v in rows:
            v["detail_url"] = urls[str(v["id"])]
    save("picked", picked)
    for p, rows in picked.items():
        print(f"== {p}사 후보 {len(rows)}건")
        for v in rows:
            print(
                v["id"],
                v["precheck"]["status"],
                "분석O" if v["analysis_supported"] else "분석X",
                v["apply_end"],
                v["region"],
                v["title"][:52],
                v["rag"],
                v["found"],
            )


async def analyze(c: httpx.AsyncClient) -> None:
    picked = load("picked")
    out: dict[str, Any] = load("analysis") if (DATA / "analysis.json").exists() else {}
    # 중간에 끊겼다 다시 돌려도 이미 요청한 작업은 새로 요청하지 않고 이어서 기다린다
    jobs = {
        int(i): a["job_id"]
        for i, a in out.items()
        if a.get("job_id") and a["status"] not in ("done", "failed")
    }
    for p, rows in picked.items():
        used = sum(a["new"] and a["for"] == p for a in out.values())
        for v in rows:
            key = str(v["id"])
            if v["precheck"]["status"] == "no" or not v["analysis_supported"]:
                continue
            if key in out or v["id"] in jobs:
                continue
            state = (
                (await c.get(f"/v1/announcements/{key}/analysis/state")).raise_for_status().json()
            )
            if state["state"] == "done":
                out[key] = {"status": "done", "new": False, "for": p}
                continue
            if used >= MAX_ANALYSES:
                continue
            r = (await c.post(f"/v1/announcements/{key}/analysis")).raise_for_status().json()
            out[key] = {
                "status": r["status"],
                "new": r["status"] != "done",
                "for": p,
                "job_id": r.get("job_id"),
            }
            if r.get("job_id"):
                jobs[v["id"]] = r["job_id"]
                used += 1
    print("기다릴 분석", len(jobs), flush=True)
    save("analysis", out)
    waiting = dict(jobs)
    deadline = time.time() + 2400
    while waiting and time.time() < deadline:
        await asyncio.sleep(5)
        for i, j in list(waiting.items()):
            r = (await c.get(f"/v1/analysis-jobs/{j}")).raise_for_status().json()
            if r["status"] in ("done", "failed"):
                del waiting[i]
                out[str(i)] |= {
                    "status": r["status"],
                    "error_code": r["error_code"],
                    "error": r["error"],
                    "files": [{"name": f["name"], "parse": f["parse_status"]} for f in r["files"]],
                }
                print(i, r["status"], r["error_code"], f"누적 ${spent():.4f}", flush=True)
        save("analysis", out)
        if spent() > STOP_USD:
            print("비용 한도에 가까워 멈춤. 남은 작업", waiting)
            break
    print("끝나지 않은 것", waiting)


async def judge(c: httpx.AsyncClient) -> None:
    analysis = {i for i, a in load("analysis").items() if a["status"] == "done"}
    out: dict[str, dict[str, Any]] = {p: {} for p in COMPANY}
    for i in sorted(analysis, key=int):  # 같은 공고를 두 페르소나로 모두 판정해 비교한다
        for p, cid in COMPANY.items():
            for _ in range(4):  # 정성 의견이 5개를 넘으면 나머지는 서버가 뒤에서 만든다
                r = (
                    (
                        await c.post(
                            "/v1/eligibility", json={"announcement_id": int(i), "company_id": cid}
                        )
                    )
                    .raise_for_status()
                    .json()
                )
                if "opinion_partial" not in r["warnings"]:
                    break
                await asyncio.sleep(5)
            out[p][i] = r
        if spent() > STOP_USD:
            print("비용 한도에 가까워 멈춤", i)
            break
    save("eligibility", out)
    for p, rows in out.items():
        for i, r in rows.items():
            print(
                p,
                i,
                r["overall"],
                r["warnings"],
                [(x["status"], x["text"][:40]) for x in r["conditions"] if x["status"] != "met"][
                    :8
                ],
            )


async def main() -> None:
    async with httpx.AsyncClient(base_url=API, headers=login(), timeout=120) as c:
        await {"search": search, "analyze": analyze, "judge": judge}[sys.argv[1]](c)
    print(f"지금까지 쓴 비용 ${spent():.4f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    asyncio.run(main())
