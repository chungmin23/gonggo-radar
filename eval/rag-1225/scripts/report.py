"""data/run1~3.json → 표(콘솔)와 RAG_평가.png. 문서의 숫자는 모두 여기서 나온다.

matplotlib이 필요하다. 팀 환경에는 넣지 않고 따로 만든 환경에서 돌렸다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parents[1]
TYPES = {"all": "전체 (20)", "K": "키워드형 (7)", "S": "문장형 (7)", "Q": "질문형 (6)"}
INK, MUTED, GRID, BG = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
runs = [json.loads((OUT / "data" / f"run{n}.json").read_text(encoding="utf-8")) for n in (1, 2, 3)]
every = [q for r in runs for q in r]


def part(rows: list[dict], t: str) -> list[dict]:
    return [q for q in rows if t == "all" or q["id"].startswith(t)]


def rate(rows: list[dict], f) -> str:  # noqa: ANN001
    n = sum(map(f, rows))
    return f"{n}/{len(rows)} ({n / len(rows):.0%})"


first_s = lambda q: q["search_star_rank"] == 1  # noqa: E731
first_r = lambda q: q["rag_star_rank"] == 1  # noqa: E731
in_s = lambda q: q["search_star_rank"] is not None  # noqa: E731
in_r = lambda q: q["rag_star_rank"] is not None  # noqa: E731
for t, name in TYPES.items():
    for label, rows in (("1회차", runs[0]), ("2회차", runs[1]), ("3회차", runs[2]), ("합계", every)):
        p = part(rows, t)
        print(name, label, "검색1등", rate(p, first_s), "RAG1순위", rate(p, first_r), "검색5안", rate(p, in_s), "추천안", rate(p, in_r))
print("1순위 비교(60): RAG만 맞음", sum(first_r(q) and not first_s(q) for q in every), "검색만 맞음", sum(first_s(q) and not first_r(q) for q in every))
print("상위 5건에 ★ 있을 때 RAG 1순위", rate([q for q in every if in_s(q)], first_r), "검색 1등", rate([q for q in every if in_s(q)], first_s))
print("★가 있었는데 추천에서 빠짐", [(n, q["id"]) for n, r in enumerate(runs, 1) for q in r if in_s(q) and not in_r(q)])
for label, rows in (("1회차", runs[0]), ("합계", every)):
    raw = sum(len(x["citations"]) for q in rows for x in q["llm_output"]["recommendations"])
    kept = [c | {"id": x["announcement_id"]} for q in rows for x in q["response"]["recommendations"] for c in x["citations"]]
    warn = [w for q in rows for w in q["response"]["warnings"]]
    refs = {(q["id"], c["ref"]) for q in rows for x in q["llm_output"]["recommendations"] for c in x["citations"]}
    fixed = sum((q["id"], c["ref"]) not in refs for q in rows for x in q["response"]["recommendations"] for c in x["citations"])
    print(label, "인용", raw, "통과", len(kept), "제목 줄 인용", sum(c["ref"].endswith(":1") for c in kept), "줄 번호 고침", fixed, "경고", warn, "추천 수", sum(len(q["response"]["recommendations"]) for q in rows))
    nf = [q for q in rows if q["response"]["not_found"]["value"]]
    print("  not_found", [(q["id"], q["search_star_rank"]) for q in nf], "★ 없는데 추천함", [q["id"] for q in rows if not in_s(q) and q not in nf])
    for k in ("search", "answer", "total"):
        v = sorted(q["response"]["elapsed_ms"][k] for q in rows)
        print("  시간", k, f"평균 {sum(v) / len(v) / 1000:.1f}s p95 {v[-(-len(v) * 95 // 100) - 1] / 1000:.1f}s 최대 {v[-1] / 1000:.1f}s")
    ans = [c for q in rows for c in q["calls"] if "search_answer" in c["prompt_version"]]
    print("  비용", f"${sum(q['cost_usd'] for q in rows) / len(rows):.6f}", "답 쓰기 토큰", sum(c["input_tokens"] for c in ans) / len(ans), sum(c["output_tokens"] for c in ans) / len(ans), "해석 대체", sum(q["response"]["interpreted"]["fallback"] for q in rows))
for i in range(20):
    print("|", runs[0][i]["id"], "|", runs[0][i]["query"], "|", " · ".join(str(r[i]["search_star_rank"] or "-") for r in runs), "|", " · ".join("없음" if r[i]["response"]["not_found"]["value"] else str(r[i]["rag_star_rank"] or "-") for r in runs), "|")

plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 18})
fig, ax = plt.subplots(figsize=(16, 9), dpi=100, facecolor=BG)
fig.subplots_adjust(left=0.07, right=0.95, top=0.78, bottom=0.10)
fig.text(0.07, 0.93, "AI가 본문을 읽고 고르면 정답을 1순위로 더 자주 올립니다", fontsize=30, fontweight="bold", color=INK)
fig.text(0.07, 0.875, "★ 공고가 맨 위에 나온 비율 · 질문 20개 · 3회 평균 · 같은 검색 결과 5건 안에서 비교", fontsize=17, color=MUTED)
ax.set_facecolor(BG)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.spines["bottom"].set_color(GRID)
ax.grid(axis="y", color=GRID, linewidth=1)
ax.set_axisbelow(True)
ax.tick_params(length=0, colors=MUTED)
for k, (label, f, color) in enumerate((("검색 1등", first_s, "#2a78d6"), ("RAG 1순위 추천", first_r, "#eb6834"))):
    ys = [sum(map(f, part(every, t))) / len(part(every, t)) * 100 for t in TYPES]
    xs = [i + (k - 0.5) * 0.34 for i in range(4)]
    ax.bar(xs, ys, width=0.32, color=color, label=label)
    for x, y in zip(xs, ys, strict=True):
        ax.text(x, y + 1.5, f"{y:.0f}%", ha="center", color=INK, fontsize=20)
ax.set_xticks(range(4), TYPES.values(), color=INK, fontsize=20)
ax.set_ylim(0, 100)
ax.set_yticks(range(0, 101, 20), [f"{v}%" for v in range(0, 101, 20)])
ax.legend(loc="lower left", ncol=2, frameon=False, bbox_to_anchor=(0, 1.0))
fig.savefig(OUT / "RAG_평가.png")
