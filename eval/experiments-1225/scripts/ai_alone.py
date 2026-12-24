"""실험 ③: 웹 검색 없는 AI에게 같은 20문항을 물어보고, 답한 공고를 DB 제목과 대조한다.

python ai_alone.py ask                    → data/ai_alone_raw.json (문항당 1회)
python ai_alone.py judge <v3.tape.json>   → data/ai_alone.json (분류 + 공고 레이더 비교)
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import common
from pydantic import BaseModel

TODAY = date(2026, 12, 24)
PROMPT = "다음 조건에 맞는 한국 정부지원사업 공고를 최대 5개, 공고명·기관·마감일로 알려 줘: {q}"


class Item(BaseModel):
    title: str
    organization: str
    deadline: str


class Answer(BaseModel):
    announcements: list[Item]


async def ask() -> None:
    common.setup()
    ev = common.load_scorer()
    from llm.client import LLMClient
    from shared.settings import get_settings

    rec = common.Recorder()
    llm = common.TaggedLLM(LLMClient(recorder=rec), "exp1225-ai-alone")
    model = get_settings().LLM_MAIN

    async def one(q: dict) -> dict:
        # llm_calls.purpose는 DB가 정한 값만 받는다. 새 값을 넣으려면 마이그레이션이 필요해
        # 기존 값을 쓰고 prompt_version(exp1225-ai-alone)으로 구분한다
        out = await llm.chat_structured(
            purpose="search_interpret",
            model=model,
            messages=[{"role": "user", "content": PROMPT.format(q=q["query"])}],
            response_model=Answer,
        )
        return {"id": q["id"], "query": q["query"], "answer": [i.model_dump() for i in out.announcements]}

    rows = await asyncio.gather(*(one(q) for q in ev.load_questions()))
    out = {"model": model, "prompt": PROMPT, "web_search": False, "rows": rows, "calls": rec.rows}
    (common.DATA / "ai_alone_raw.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(r["id"], r["query"], *(f"\n   - {i['title']} | {i['organization']} | {i['deadline']}" for i in r["answer"]))


def similar(titles: list[str]) -> list[list[dict]]:
    """제목마다 DB에서 pg_trgm 유사도 상위 3건 (읽기만 한다)."""
    sql = (
        "select coalesce(json_agg(x),'[]') from (select t.n, a.id, a.source||':'||a.source_id as key, a.title, a.organization, a.apply_end, "
        "round(similarity(a.title,t.title)::numeric,3) as sim, round(word_similarity(t.title,a.title)::numeric,3) as wsim "
        "from json_array_elements_text(:'titles'::json) with ordinality t(title,n) cross join lateral "
        "(select * from announcements b order by similarity(b.title,t.title) desc, b.id limit 3) a order by t.n, sim desc) x;"
    )
    p = subprocess.run(
        ["docker", "exec", "-i", "supabase_db_gonggo-radar", "psql", "-U", "postgres", "-d", "postgres", "-At", "-v", "ON_ERROR_STOP=1"],
        input="\\set titles '" + json.dumps(titles, ensure_ascii=False).replace("\\", "\\\\").replace("'", "''") + "'\n" + sql,
        capture_output=True, encoding="utf-8", check=True,
    )
    out: list[list[dict]] = [[] for _ in titles]
    for r in json.loads(p.stdout):
        out[r.pop("n") - 1].append(r)
    return out


def name_only(title: str) -> str:
    """AI가 공고명 칸에 덧붙인 설명(" — …")은 떼고 이름만 비교한다 (AI에게 유리한 쪽)."""
    return re.split(r"\s[—–]\s", title)[0].strip()


def classify(sim: float) -> str:
    return "real" if sim >= 0.6 else "similar" if sim >= 0.4 else "absent"


def parse_deadline(text: str) -> date | None:
    m = re.search(r"(20\d\d)\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})", text)
    try:
        return date(*map(int, m.groups())) if m else None
    except ValueError:
        return None


async def judge(tape_path: Path) -> None:
    common.setup()
    ev = common.load_scorer()
    from schemas.search import SearchFilters, SearchRequest
    from search.service import run_search
    from shared.db import get_db
    from shared.settings import get_settings

    raw = json.loads((common.DATA / "ai_alone_raw.json").read_text(encoding="utf-8"))
    questions = {q["id"]: q for q in ev.load_questions()}
    flat = [(r, i) for r in raw["rows"] for i in r["answer"]]
    as_is = similar([i["title"] for _, i in flat])
    cleaned = similar([name_only(i["title"]) for _, i in flat])
    for (r, i), near, raw_near in zip(flat, cleaned, as_is, strict=True):
        best = near[0]
        sim = float(best["sim"])
        d = parse_deadline(i["deadline"])
        star = next(g.keys for g in questions[r["id"]]["gold"] if g.star)
        i |= {
            "nearest": near,
            "class": classify(sim),
            "class_with_description": classify(float(raw_near[0]["sim"])),
            "is_star": best["key"] in star and sim >= 0.6,
            "deadline_parsed": d.isoformat() if d else None,
            "expired": d < TODAY if d else None,
        }

    s, db = get_settings(), get_db()
    tape = common.Tape(tape_path, True, fast=True)
    llm = common.TaggedLLM(None, "replay", tape)
    radar: dict[str, list] = {}
    for name, open_only in (("eval", False), ("service", True)):
        rows = []
        for q in questions.values():
            req = SearchRequest(query=q["query"], filters=SearchFilters(open_only=open_only), limit=5)
            res = await run_search(ev.SupabaseSearchRepo(db), llm, req, small_model=s.LLM_SMALL, embedding_model=s.EMBEDDING_MODEL)
            ids = [i.id for i in res.items] + [d.id for i in res.items for d in i.duplicates]
            key = {r["id"]: f"{r['source']}:{r['source_id']}" for r in db.table("announcements").select("id,source,source_id").in_("id", ids).execute().data}
            star = next(g.keys for g in q["gold"] if g.star)
            rows.append(
                {
                    "id": q["id"],
                    "query": q["query"],
                    "items": [
                        {
                            "key": key[i.id],
                            "title": i.title,
                            "organization": i.organization,
                            "apply_end": i.apply_end.isoformat() if i.apply_end else None,
                            "expired": i.apply_end < TODAY if i.apply_end else None,
                            "is_star": bool(({key[i.id]} | {key[d.id] for d in i.duplicates}) & star),
                        }
                        for i in res.items
                    ],
                }
            )
        radar[name] = rows
    out = {k: raw[k] for k in ("model", "prompt", "web_search")} | {"today": TODAY.isoformat(), "ai": raw["rows"], "radar": radar}
    (common.DATA / "ai_alone.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n = len(flat)
    print("AI 답", n, {c: sum(i["class"] == c for _, i in flat) for c in ("real", "similar", "absent")},
          "마감 지남", sum(i["expired"] is True for _, i in flat), "날짜 모름", sum(i["expired"] is None for _, i in flat),
          "★ 문항", sum(any(i["is_star"] for i in r["answer"]) for r in raw["rows"]), "답 없는 문항", sum(not r["answer"] for r in raw["rows"]))
    for k, rows in radar.items():
        items = [i for r in rows for i in r["items"]]
        print(k, len(items), "마감 지남", sum(i["expired"] is True for i in items), "날짜 없음", sum(i["expired"] is None for i in items),
              "★ 문항", sum(any(i["is_star"] for i in r["items"]) for r in rows))
    for r, i in flat:
        if i["class"] != "absent" or float(i["nearest"][0]["wsim"]) >= 0.5:
            print(r["id"], i["class"], i["nearest"][0]["sim"], i["nearest"][0]["wsim"], "|", i["title"], "|", i["organization"], "→", i["nearest"][0]["title"], "|", i["nearest"][0]["organization"])


if __name__ == "__main__":
    asyncio.run(ask() if sys.argv[1] == "ask" else judge(Path(sys.argv[2])))
