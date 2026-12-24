"""data/*.json → 표(콘솔)·그래프(PNG). 문서의 숫자는 모두 여기서 나온 값이다.

matplotlib이 필요하다. 팀 환경(apps/api/.venv)에는 넣지 않고 따로 만든 환경에서 돌렸다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).resolve().parents[1]
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 18})
INK, MUTED, GRID, BG = "#0b0b0b", "#52514e", "#e1e0d9", "#fcfcfb"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
# 2026-12-24 OpenAI 공식 가격 (100만 토큰당 달러: 입력, 출력)
OFFICIAL = {"gpt-6-luna": (0.10, 0.50), "gpt-6-sol": (2.00, 10.00), "text-embedding-3-small": (0.02, 0)}
KRW, DAYS = 1400, 30
TYPES = {"all": "전체 (20)", "K": "키워드형 (7)", "S": "문장형 (7)", "Q": "질문형 (6)"}


def load(name: str) -> dict:
    return json.loads((OUT / "data" / f"{name}.json").read_text(encoding="utf-8"))


def cost(calls: list[dict]) -> float:
    return sum(c["input_tokens"] * OFFICIAL[c["model"]][0] + c["output_tokens"] * OFFICIAL[c["model"]][1] for c in calls) / 1e6


def axes(title: str, sub: str):  # noqa: ANN201
    fig, ax = plt.subplots(figsize=(16, 9), dpi=100, facecolor=BG)
    fig.subplots_adjust(left=0.07, right=0.93, top=0.80, bottom=0.14)
    fig.text(0.07, 0.93, title, fontsize=30, fontweight="bold", color=INK)
    fig.text(0.07, 0.875, sub, fontsize=17, color=MUTED)
    ax.set_facecolor(BG)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, colors=MUTED)
    return fig, ax


def versions() -> None:
    names = ["V1", "V2", "V3", "V4", "V5"]
    d = [load(n) for n in names]
    for n, x in zip(names, d, strict=True):
        a = x["aggregate"]["all"]
        print(n, x["meta"]["timeout_seconds"], *(f"{a[m]['mean']:.3f} ({a[m]['min']:.3f}~{a[m]['max']:.3f})" for m in ("hit1", "hit3", "mrr_star", "ndcg10", "recall10")), f"{x['time_ms']['mean'] / 1000:.1f}s p95 {x['time_ms']['p95'] / 1000:.1f}s", "대체", x["fallbacks"])
    fig, ax = axes("원래 단어를 기본으로 쓰자(V3) 정확도가 올랐습니다", "질문 20개 · 3회 평균 · 세로선은 회차별 최소~최대 · 같은 정답(★)으로 다시 채점")
    offsets = {"hit3": 0, "mrr_star": 0.0, "hit1": 0}
    for (m, label), color in zip((("hit3", "Hit@3 (3등 안)"), ("mrr_star", "MRR★"), ("hit1", "Hit@1 (1등)")), SERIES, strict=True):
        v = [x["aggregate"]["all"][m] for x in d]
        y = [i["mean"] for i in v]
        xs = [i + offsets[m] for i in range(5)]
        ax.vlines(xs, [i["min"] for i in v], [i["max"] for i in v], color=color, alpha=0.3, linewidth=5)
        ax.plot(xs, y, color=color, linewidth=3, marker="o", markersize=11, markeredgecolor=BG, markeredgewidth=2, label=label)
        for i, val in enumerate(y):
            ax.annotate(f"{val:.2f}", (xs[i], val), textcoords="offset points", xytext=(12, 10), color=INK, fontsize=17)
    ax.set_xticks(range(5), ["V1\n해석 실패 시\n원문 통째로", "V2\n실패 시\n단어로 나누기", "V3\n원래 단어 기본\n(PR #43)", "V4\nV3 + 캐시", "V5\nV3 + HyDE"], color=INK)
    ax.set_xlim(-0.3, 4.45)
    ax.set_ylim(0, 1)
    ax.legend(loc="upper left", ncol=3, frameon=False, bbox_to_anchor=(0, 1.08))
    fig.savefig(OUT / "01_버전별_정확도.png")


def components() -> None:
    d = load("components")
    parts = [d] + [load(f"components_x{i}") for i in (1, 2, 3)]
    arms = {"keyword": "키워드만", "vector": "뜻(벡터)만", "both": "합친 방식 (지금)"}
    fig, ax = axes("합친 방식은 질문형에 강하고, 전체는 키워드만과 비슷합니다", "MRR★ (★ 공고가 위에 나올수록 1에 가까움) · 질문 20개 · 3회 평균 · 같은 해석 결과를 세 방식에 넣음")
    for k, (arm, label) in enumerate(arms.items()):
        for t in TYPES:
            a = d[arm]["aggregate"][t]
            ten = [r["summary"][t] for p in parts for r in p[arm]["runs"]]
            print(label, TYPES[t], *(f"{a[m]['mean']:.3f}" for m in ("hit1", "hit3", "mrr_star")), "| 10회", *(f"{sum(x[m] for x in ten) / 10:.3f}" for m in ("hit1", "hit3", "mrr_star")))
        ys = [d[arm]["aggregate"][t]["mrr_star"]["mean"] for t in TYPES]
        xs = [i + (k - 1) * 0.25 for i in range(4)]
        ax.bar(xs, ys, width=0.235, color=SERIES[k], label=label)
        for x, y in zip(xs, ys, strict=True):
            ax.text(x, y + 0.012, f"{y:.2f}", ha="center", color=INK, fontsize=17)
    ax.set_xticks(range(4), TYPES.values(), color=INK)
    ax.set_ylim(0, 0.85)
    ax.legend(loc="upper left", ncol=3, frameon=False, bbox_to_anchor=(0, 1.08))
    fig.savefig(OUT / "02_구성요소_비교.png")


def paired() -> None:
    d = load("paired")
    for a in ("old", "v3", "by_type", "skip"):
        for t in TYPES:
            for name, n in (("3회", 3), ("10회", 10)):
                rs = [r["summary"][t] for r in d[a]["runs"][:n]]
                print(a, TYPES[t], name, *(f"{sum(x[m] for x in rs) / n:.3f}" for m in ("hit1", "hit3", "mrr_star")))
    for n in ("skip_short", "by_type", "V3"):
        x = load(n)
        print(n, "3회", {t: [round(x["aggregate"][t][m]["mean"], 3) for m in ("hit1", "hit3", "mrr_star")] for t in TYPES}, x["time_ms"])
        for i in range(20):
            print("  ", x["runs"][0]["questions"][i]["id"], [r["questions"][i]["star_rank"] for r in x["runs"]], end="")
        print()


def costs() -> None:
    v3 = load("V3")
    per_q = {q["id"]: 0.0 for q in v3["runs"][0]["questions"]}
    for r in v3["runs"]:
        chat = [c for c in r["calls"] if c["purpose"] == "search_interpret"]
        assert len(chat) == 20  # 질문 순서대로 1번씩
        for q, c in zip(r["questions"], chat, strict=True):
            per_q[q["id"]] += cost([c]) / 3
    embed = cost([c for r in v3["runs"] for c in r["calls"] if c["purpose"] == "search_embed"]) / 60
    search = sum(per_q.values()) / 20 + embed
    skipped = {"K1", "K2", "K3", "K4", "K5", "K7"}
    skip = sum(v for k, v in per_q.items() if k not in skipped) / 20 + embed
    print(f"검색 1회 ${search:.6f}, 해석 생략 켬 ${skip:.6f} ({skip / search - 1:+.0%})")
    an = load("cost_analysis")
    analysis = sum(cost(a["calls"]) for a in an) / len(an)
    js = [j for a in an for j in a["judgements"]]
    judge = sum(cost(j["calls"]) for j in js) / len(js)
    plans = [load(f"cost_plan_{i}") for i in range(1, 6)]
    plan = sum(cost(p["calls"]) for p in plans) / 5
    evaluate = sum(cost([c for c in p["calls"] if c["purpose"] == "plan_evaluate"]) for p in plans) / 5
    luna = sum(c["input_tokens"] * 0.1 + c["output_tokens"] * 0.5 for p in plans for c in p["calls"]) / 1e6 / 5
    print(f"분석 ${analysis:.5f} 판정 ${judge:.6f} 계획서 ${plan:.4f} (평가 ${evaluate:.4f}, {evaluate / plan:.0%}) 평가도 luna면 ${luna:.4f}")
    for p in ("plan_generate", "plan_improve", "plan_evaluate"):
        cs = [c for x in plans for c in x["calls"] if c["purpose"] == p]
        print(p, "계획서당 호출", len(cs) / 5, "입력", sum(c["input_tokens"] for c in cs) / 5, "출력", sum(c["output_tokens"] for c in cs) / 5, f"${cost(cs) / 5:.5f}", "호출당 ms", sum(c["latency_ms"] for c in cs) / len(cs))
    print("계획서 시간", sum(p["elapsed_ms"] for p in plans) / 5)
    new_all, new_biz = 108 / 7, 93 / 7  # 12/14~12/20 등록일 기준
    emb_total = 531678 * 0.02 / 1e6
    emb_day = new_all * emb_total / 1158
    print(f"수집 임베딩 전체 ${emb_total:.5f} 하루 {new_all:.1f}건 ${emb_day:.6f}; 분석 하루 {new_biz:.1f}건 ${new_biz * analysis:.4f}; 1,043건 모두 분석 ${1043 * analysis:.2f}")
    totals = []
    for n in (10, 100, 1000):
        row = {"검색": 5 * n * search, "판정": n * judge, "계획서": 0.2 * n * plan, "분석(고정)": new_biz * analysis, "임베딩(고정)": emb_day}
        day = sum(row.values())
        totals.append((row["계획서"] * DAYS, (day - row["계획서"]) * DAYS))
        print(n, {k: round(v, 4) for k, v in row.items()}, f"하루 ${day:.2f} = {day * KRW:,.0f}원, 한 달 ${day * DAYS:.2f} = {day * DAYS * KRW:,.0f}원, 1인당 월 ${day * DAYS / n:.2f}", f"계획서 {row['계획서'] / day:.0%}", f"평가 luna면 월 ${(day - row['계획서'] + 0.2 * n * luna) * DAYS:.2f}")
    fig, ax = axes("비용의 대부분은 계획서, 그중에서도 AI 평가입니다", "한 달(30일) 예상 AI 비용 · 1명당 하루 검색 5회, 판정 1건, 계획서 0.2건 · 1달러 = 1,400원")
    xs = range(3)
    ax.bar(xs, [t[1] for t in totals], width=0.45, color=SERIES[1], label="검색 + 판정 + 공고 분석 + 임베딩")
    ax.bar(xs, [t[0] for t in totals], bottom=[t[1] for t in totals], width=0.45, color=SERIES[0], edgecolor=BG, linewidth=2, label="계획서 작성·평가·개선")
    top = sum(totals[-1])
    for i, t in enumerate(totals):
        s = sum(t)
        ax.text(i, s + top * 0.02, f"약 ${s:,.0f}\n({s * KRW / 10000:,.1f}만 원)", ha="center", color=INK, fontsize=20, fontweight="bold")
    ax.set_xticks(xs, ["10명", "100명", "1,000명"], color=INK, fontsize=20)
    ax.set_ylabel("달러 / 월", color=MUTED)
    ax.set_ylim(0, top * 1.22)
    ax.legend(loc="upper left", frameon=False)
    fig.savefig(OUT / "04_사용자규모별_비용.png")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    versions()
    components()
    paired()
    costs()
