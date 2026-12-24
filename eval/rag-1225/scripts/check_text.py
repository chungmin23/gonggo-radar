"""AI가 쓴 문장(answer·reason)을 코드로 살펴본다: 근거에 없는 숫자, 자격 판정처럼 읽히는 말.

사람이 확인할 후보를 고르는 용도다. 뜻이 맞는지는 판단하지 못한다.
"""

from __future__ import annotations

import json
import re
import sys

import run_rag
from search.answer import SupabaseAnswerRepo, to_doc
from shared.db import get_db

JUDGE = re.compile(r"[^.]*(?:신청하실 수|신청할 수 있|지원 가능합|자격을? (?:갖|충족|채)|충족)[^.]*\.")
NUM = re.compile(r"\d[\d,.]*\d|\d")


def nums(text: str) -> set[str]:
    return {n.replace(",", "").lstrip("0") for n in NUM.findall(text)}


sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
repo = SupabaseAnswerRepo(get_db())
out = []
for run in "123":
    for q in json.loads((run_rag.DATA / f"run{run}.json").read_text(encoding="utf-8")):
        res = q["response"]
        docs = [to_doc(r) for r in repo.evidence_rows([i["id"] for i in res["items"]])]
        known = nums(q["query"] + "\n".join("\n".join(d.lines) for d in docs))
        text = "\n".join([res["answer"] or "", *(r["reason"] for r in res["recommendations"])])
        extra = sorted(nums(text) - known - {str(len(res["recommendations"]))})
        judge = [m.group(0).strip() for m in JUDGE.finditer(text)]
        if extra or judge:
            out.append({"run": int(run), "id": q["id"], "unknown_numbers": extra, "judge": judge})
run_rag.save("text_check", out)
print(json.dumps(out, ensure_ascii=False, indent=1))
