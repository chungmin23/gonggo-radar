"""20문항과 100문항을 나란히: 평균, 부트스트랩 95% 신뢰구간, 그래프.

    python syn_report.py <20문항 결과 폴더>   # V2.json, V3.json, components.json, paired.json (PR #44의 data/)

- 부트스트랩: 문항을 단위로 복원 추출 10,000번 (난수 고정). 여러 번 돌린 문항은 먼저 문항별 평균을 낸다.
  같은 문항을 여러 번 돌려도 문항 수가 늘지는 않으므로 회차를 따로 세지 않는다.
- 차이는 같은 문항끼리 뺀 값으로 계산한다.
- numpy·matplotlib이 필요하다. 팀 환경에는 넣지 않고 따로 만든 환경에서 돌렸다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "eval" / "experiments-1225"
B, SEED = 10_000, 1225
TYPES = {"all": "전체", "K": "키워드형", "S": "문장형", "Q": "질문형"}
METRICS = {
    "hit1": lambda r: float(r == 1),
    "hit3": lambda r: float(r is not None and r <= 3),
    "mrr_star": lambda r: 1 / r if r else 0.0,
}
ARMS = {"V2": "V2 (main)", "V3": "V3 (PR #43)", "keyword": "키워드만", "vector": "벡터만", "RAG": "RAG 1순위"}
sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]


def load(path: Path):  # noqa: ANN201
    return json.loads(path.read_text(encoding="utf-8"))


def ranks(runs: list[list[dict]], key: str = "star_rank") -> dict[str, list]:
    return {q["id"]: [next(x for x in r if x["id"] == q["id"])[key] for r in runs] for q in runs[0]}


old = Path(sys.argv[1])
comp, paired = load(old / "components.json"), load(old / "paired.json")
rag20 = [load(REPO / "eval" / "rag-1225" / "data" / f"run{n}.json") for n in (1, 2, 3)]
qs = lambda d: [r["questions"] for r in d["runs"]]  # noqa: E731
new = lambda n: load(OUT / "data" / f"07_{n}.json")  # noqa: E731
rag100 = new("RAG")
SETS = {
    "20": {
        "V2": ranks(qs(load(old / "V2.json"))), "V3": ranks(qs(load(old / "V3.json"))),
        "keyword": ranks(qs(comp["keyword"])), "vector": ranks(qs(comp["vector"])),
        "RAG": ranks(rag20, "rag_star_rank"), "RAG_base": ranks(rag20, "search_star_rank"),
        "old10": ranks(qs(paired["old"])), "V3_10": ranks(qs(paired["v3"])),
    },
    "100": {n: ranks([new(n)]) for n in ("V2", "V3", "keyword", "vector", "nocat")}
    | {"RAG": ranks([rag100], "rag_star_rank"), "RAG_base": ranks([rag100], "search_star_rank")},
}


def values(s: str, arm: str, metric: str, t: str = "all") -> np.ndarray:
    return np.array([np.mean([METRICS[metric](r) for r in rs]) for q, rs in SETS[s][arm].items() if t == "all" or q[0] == t])


def boot(v: np.ndarray) -> dict[str, float]:
    idx = np.random.default_rng(SEED).integers(0, len(v), (B, len(v)))
    lo, hi = np.percentile(v[idx].mean(axis=1), [2.5, 97.5])
    return {"mean": round(float(v.mean()), 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4)}


out: dict = {"meta": {"bootstrap": B, "seed": SEED, "unit": "문항"}, "level": {}, "diff": {}}
for s, arms in SETS.items():
    n = len(arms["V3"])
    for arm in arms:
        for t in TYPES:
            for m in METRICS:
                out["level"][f"{s}|{arm}|{t}|{m}"] = boot(values(s, arm, m, t))
    pairs = [("V3", "V2"), ("V3", "keyword"), ("V3", "vector"), ("vector", "keyword"), ("RAG", "RAG_base")]
    for a, b in pairs + ([("V3_10", "old10")] if s == "20" else [("nocat", "V3")]):
        for t in TYPES:
            for m in METRICS:
                d = values(s, a, m, t) - values(s, b, m, t)
                out["diff"][f"{s}|{a}-{b}|{t}|{m}"] = boot(d) | {"up": int((d > 1e-9).sum()), "down": int((d < -1e-9).sum())}
f3 = lambda x: f"{x['mean']:.3f} ({x['lo']:.2f}~{x['hi']:.2f})"  # noqa: E731
for s in SETS:
    print("==", s)
    for arm in SETS[s]:
        for t in TYPES:
            print(f"{arm:9}", TYPES[t], *(f3(out["level"][f"{s}|{arm}|{t}|{m}"]) for m in METRICS), sep=" | ")
for k, v in out["diff"].items():
    if "|all|" in k or "RAG" in k and "hit1" in k:
        print(k, f"{v['mean']:+.3f} ({v['lo']:+.2f}~{v['hi']:+.2f}) 오른 문항 {v['up']} 내린 문항 {v['down']}")

# 100문항에서 ★를 놓친 까닭: 해석이 붙인 필터가 ★를 뺐는지
syn = {q["id"]: q for q in load(REPO / "eval" / "search-questions-synthetic.json")["questions"]}
v2, v3 = {r["id"]: r for r in new("V2")}, {r["id"]: r for r in new("V3")}


def cut(r: dict) -> str | None:
    q = syn[r["id"]]
    if r["category_std"] and q["category_std"] not in r["category_std"]:
        return "분야"
    if r["region"] and q["region"] and not set(q["region"]) & {*r["region"], "전국"}:
        return "지역"
    return None


miss = {"3등 밖": [r for r in v3.values() if (r["star_rank"] or 99) > 3], "10등 밖": [r for r in v3.values() if not r["star_rank"]]}
out["v3_miss"] = {k: {"문항": len(v), "분야 필터": sum(cut(r) == "분야" for r in v), "지역 필터": sum(cut(r) == "지역" for r in v)} for k, v in miss.items()}
print(out["v3_miss"], "분야 필터를 붙인 문항", sum(bool(r["category_std"]) for r in v3.values()), "그중 틀림", sum(cut(r) == "분야" for r in v3.values()))
fb = [i for i, r in v2.items() if r["fallback"]]
print("V2 해석 실패", fb, [(v2[i]["star_rank"], v3[i]["star_rank"]) for i in fb])
rest = [i for i in v2 if i not in fb]
for m, f in METRICS.items():
    print("실패 뺀 문항", len(rest), m, *(round(np.mean([f(v[i]["star_rank"]) for i in rest]), 3) for v in (v2, v3)))
for src in ("bizinfo", "kstartup"):
    ids = [i for i in v3 if syn[i]["source"] == src]
    print(src, len(ids), {a: round(np.mean([SETS["100"][a][i][0] == 1 for i in ids]), 3) for a in ("V2", "V3", "keyword", "vector", "RAG")})
print("RAG만 맞음", sum(r["rag_star_rank"] == 1 and r["search_star_rank"] != 1 for r in rag100), "검색만", sum(r["rag_star_rank"] != 1 and r["search_star_rank"] == 1 for r in rag100))
cites = [len(x["citations"]) for r in rag100 for x in (r["llm_output"] or {"recommendations": []})["recommendations"]]
kept = [len(x["citations"]) for r in rag100 for x in r["recommendations"]]
nf = [r for r in rag100 if r["not_found"]["value"]]
el = sorted(r["elapsed_ms"]["total"] for r in rag100)
out["rag100"] = {
    "citations": sum(cites), "verified": sum(kept), "recommendations": len(kept), "answer_missing": sum(r["answer"] is None for r in rag100),
    "warnings": [w for r in rag100 for w in r["warnings"]], "not_found": len(nf), "not_found_but_star_in_top5": sum(r["search_star_rank"] is not None for r in nf),
    "star_missing_but_recommended": sum(r["search_star_rank"] is None and not r["not_found"]["value"] for r in rag100),
    "mean_ms": sum(el) / 100, "p95_ms": el[94], "answer_cost_usd": sum(r["answer_cost_usd"] for r in rag100) / 100, "search_cost_usd": sum(r["cost_usd"] for r in v3.values()) / 100,
}
print(out["rag100"])
(OUT / "07_보조평가_100문항.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")

INK, MUTED, GRID, BG = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 18})
fig, ax = plt.subplots(figsize=(16, 9), dpi=100, facecolor=BG)
fig.subplots_adjust(left=0.07, right=0.95, top=0.78, bottom=0.10)
fig.text(0.07, 0.93, "RAG는 두 평가에서 모두 올랐고, 검색 방식끼리는 차이가 작습니다", fontsize=29, fontweight="bold", color=INK)
fig.text(0.07, 0.875, "★ 공고가 맨 위에 나온 비율 · 세로선은 95% 신뢰구간 (문항을 다시 뽑았을 때 흔들릴 수 있는 범위)", fontsize=17, color=MUTED)
ax.set_facecolor(BG)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.spines["bottom"].set_color(GRID)
ax.grid(axis="y", color=GRID, linewidth=1)
ax.set_axisbelow(True)
ax.tick_params(length=0, colors=MUTED)
for k, (s, label, color) in enumerate((("20", "기존 20문항 (3회 평균)", "#2a78d6"), ("100", "보조 100문항 (1회)", "#eb6834"))):
    for i, arm in enumerate(ARMS):
        v = out["level"][f"{s}|{arm}|all|hit1"]
        x = i + (k - 0.5) * 0.34
        ax.vlines(x, v["lo"] * 100, v["hi"] * 100, color=color, alpha=0.35, linewidth=7)
        ax.plot(x, v["mean"] * 100, "o", color=color, markersize=15, markeredgecolor=BG, markeredgewidth=2, label=label if i == 0 else None)
        ax.annotate(f"{v['mean'] * 100:.0f}%", (x, v["mean"] * 100), textcoords="offset points", xytext=(13, -6), color=INK, fontsize=19)
ax.set_xticks(range(len(ARMS)), ARMS.values(), color=INK, fontsize=20)
ax.set_xlim(-0.5, 4.6)
ax.set_ylim(0, 100)
ax.set_yticks(range(0, 101, 20), [f"{v}%" for v in range(0, 101, 20)])
ax.legend(loc="lower left", ncol=2, frameon=False, bbox_to_anchor=(0, 1.0))
fig.savefig(OUT / "07_보조평가_100문항.png")
