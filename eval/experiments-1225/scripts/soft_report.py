"""실험 08 계산과 그래프. python soft_report.py  (numpy·matplotlib이 있는 별도 환경)

부트스트랩은 문항 단위로 10,000번 (난수 고정). 20문항은 문항별 3회 평균을 먼저 낸다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parents[1]
TYPES = {"all": "전체", "K": "키워드형", "S": "문장형", "Q": "질문형"}
METRICS = {"hit1": lambda r: float(r == 1), "hit3": lambda r: float((r or 99) <= 3), "mrr_star": lambda r: 1 / r if r else 0.0}
B, SEED = 10_000, 1225
sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]


def load(name: str):  # noqa: ANN201
    return json.loads((OUT / "data" / f"{name}.json").read_text(encoding="utf-8"))


search, rag = load("08_search"), load("08_RAG")
rag["100"]["off"] = [load("07_RAG")]


def boot(v: np.ndarray) -> dict[str, float]:
    idx = np.random.default_rng(SEED).integers(0, len(v), (B, len(v)))
    lo, hi = np.percentile(v[idx].mean(axis=1), [2.5, 97.5])
    return {"mean": round(float(v.mean()), 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4)}


def values(runs: list[list[dict]], key: str, f, t: str) -> np.ndarray:  # noqa: ANN001
    ids = [q["id"] for q in runs[0] if t in ("all", q["id"][0])]
    by = [{q["id"]: q[key] for q in r} for r in runs]
    return np.array([np.mean([f(b[i]) for b in by]) for i in ids])


out: dict = {"meta": {"bootstrap": B, "seed": SEED, "bonus": "0.25/61"}, "level": {}, "diff": {}, "rag": {}}
for s in ("20", "100"):
    series = [(m, search[s], "star_rank", f) for m, f in METRICS.items()] + [("rag1", rag[s], "rag_star_rank", METRICS["hit1"])]
    for t in TYPES:
        for m, data, key, f in series:
            for arm, runs in data.items():
                out["level"][f"{s}|{arm}|{t}|{m}"] = boot(values(runs, key, f, t))
            for a, b in [("on", "off")] + ([("on", "x0")] if "x0" in data else []):
                d = values(data[a], key, f, t) - values(data[b], key, f, t)
                out["diff"][f"{s}|{a}-{b}|{t}|{m}"] = boot(d) | {"up": int((d > 1e-9).sum()), "down": int((d < -1e-9).sum())}
            if s == "20":  # 회차별
                out["level"][f"20|runs|{t}|{m}"] = [[round(float(values([r], key, f, t).mean()), 3) for r in data[a]] for a in ("off", "on")]
    for arm, runs in rag[s].items():
        rows = [q for r in runs for q in r]
        nf = [q["not_found"]["value"] if isinstance(q["not_found"], dict) else q["not_found"] for q in rows]
        cell = {"n": len(rows), "star_in_top5": sum(q["search_star_rank"] is not None for q in rows), "not_found": sum(nf),
                "wrong_first": sum(not n and q["rag_star_rank"] != 1 for n, q in zip(nf, rows, strict=True)), "warnings": sum(bool(q["warnings"]) for q in rows)}
        if "verified" in rows[0]:
            cell |= {"citations": sum(q["citations"] for q in rows), "verified": sum(q["verified"] for q in rows)}
        out["rag"][f"{s}|{arm}"] = cell
(OUT / "08_분야필터_가산점.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
for k, v in out["diff"].items():
    print(k, f"{v['mean']:+.3f} ({v['lo']:+.3f}~{v['hi']:+.3f}) 오름 {v['up']} 내림 {v['down']}")
print(json.dumps(out["rag"], ensure_ascii=False))
print({k: v for k, v in out["level"].items() if "runs|all" in k or "runs|Q" in k})
for s in ("20", "100"):
    for q in search[s]["off"][0]:
        a = [next(x["star_rank"] for x in r if x["id"] == q["id"]) for r in search[s]["off"]]
        b = [next(x["star_rank"] for x in r if x["id"] == q["id"]) for r in search[s]["on"]]
        if np.mean([METRICS["mrr_star"](x) for x in b]) - np.mean([METRICS["mrr_star"](x) for x in a]) < -0.2:
            print("크게 내림", s, q["id"], a, b)

INK, MUTED, GRID, BG = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 18})
fig, axes = plt.subplots(1, 2, figsize=(16, 9), dpi=100, facecolor=BG, sharey=True)
fig.subplots_adjust(left=0.07, right=0.97, top=0.74, bottom=0.09, wspace=0.08)
fig.text(0.07, 0.93, "분야로 거르지 않고 가산점만 주면 두 평가 모두 올랐습니다", fontsize=29, fontweight="bold", color=INK)
fig.text(0.07, 0.878, "★ 공고가 나온 비율 · 세로선은 95% 신뢰구간 (문항을 다시 뽑았을 때 흔들릴 수 있는 범위)", fontsize=17, color=MUTED)
for ax, s, title in zip(axes, ("20", "100"), ("기존 20문항 (3회 평균)", "보조 100문항 (1회)"), strict=True):
    ax.set_facecolor(BG)
    ax.set_title(title, loc="left", fontsize=20, color=INK, pad=14)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, colors=MUTED)
    for k, (arm, label, color) in enumerate((("off", "끔: 분야로 거름 (지금)", "#2a78d6"), ("on", "켬: 분야는 가산점만", "#eb6834"))):
        for i, m in enumerate(("hit1", "hit3", "rag1")):
            v, x = out["level"][f"{s}|{arm}|all|{m}"], i + (k - 0.5) * 0.36
            ax.vlines(x, v["lo"] * 100, v["hi"] * 100, color=color, alpha=0.35, linewidth=7)
            ax.plot(x, v["mean"] * 100, "o", color=color, markersize=15, markeredgecolor=BG, markeredgewidth=2, label=label if i == 0 else None)
            ax.annotate(f"{v['mean'] * 100:.0f}%", (x, v["mean"] * 100), textcoords="offset points", xytext=(12, -6), color=INK, fontsize=19)
    ax.set_xticks(range(3), ["검색 1등", "검색 3등 안", "RAG 1순위"], color=INK, fontsize=19)
    ax.set_xlim(-0.5, 2.6)
    ax.set_ylim(0, 100)
    ax.set_yticks(range(0, 101, 20), [f"{v}%" for v in range(0, 101, 20)])
h, lab = axes[0].get_legend_handles_labels()
fig.legend(h, lab, loc="upper left", bbox_to_anchor=(0.06, 0.865), ncol=2, frameon=False)
fig.savefig(OUT / "08_분야필터_가산점.png")
