"""검색 Eval 채점 (NFR-SRC-03, scripts/search_eval.py). 외부 호출 없음."""

import math

import pytest

from scripts.search_eval import Gold, aggregate, load_questions, parse_gold, score, summarize

A, B, C, D = "kstartup:1", "bizinfo:PBLN_2", "kstartup:3", "kstartup:4"


def _res(*keys):
    return [{k} for k in keys]


# ---------- 정답 칸 읽기 ----------


def test_parse_star_and_group():
    golds, marked = parse_gold(f"★`{A}` = `{B}` 이름 (설명) · `{C}` 다른 공고")
    assert marked is True
    assert [(g.keys, g.star) for g in golds] == [({A, B}, True), ({C}, False)]


def test_parse_star_inside_group_and_not_first():
    golds, marked = parse_gold(f"`{C}` 하나 · `{A}` = ★`{B}` 묶음")
    assert marked is True
    assert [(g.keys, g.star) for g in golds] == [({C}, False), ({A, B}, True)]


def test_parse_without_star_uses_first():
    golds, marked = parse_gold(f"`{A}` 하나 · `{C}` 둘")
    assert marked is False and [g.star for g in golds] == [True, False]


def test_parse_two_stars_keeps_first():
    golds, marked = parse_gold(f"★`{A}` · ★`{C}`")
    assert marked is False and [g.star for g in golds] == [True, False]


def test_load_questions_warns_without_star(tmp_path, capsys):
    p = tmp_path / "q.md"
    p.write_text(f"| K1 | A | 질문 | — | `{A}` 공고 |\n| 표 아님 |\n", encoding="utf-8")
    qs = load_questions(p)
    assert [(q["id"], q["query"]) for q in qs] == [("K1", "질문")]
    assert "K1" in capsys.readouterr().err


def test_real_questions_have_one_star_each(capsys):
    qs = load_questions()
    assert len(qs) == 20
    assert all(sum(g.star for g in q["gold"]) == 1 for q in qs)
    assert capsys.readouterr().err == ""


# ---------- 지표 ----------


@pytest.mark.parametrize(
    ("results", "recall", "rank"),
    [
        (_res(A, D), 1.0, 1),  # 묶음 중 하나만
        (_res(D, B), 1.0, 2),
        (_res(D, B, A), 1.0, 2),  # 둘 다 나와도 한 번만 셈
        ([{D}, {A, B}], 1.0, 2),  # 한 결과의 대표 행 + duplicates
        (_res(D), 0.0, None),
    ],
)
def test_group_counts_as_one_gold(results, recall, rank):
    s = score(results, [Gold({A, B}, True)])
    assert s["recall10"] == recall and s["star_rank"] == rank
    assert s["ndcg10"] == pytest.approx(1 / math.log2(rank + 1) if rank else 0.0)


def test_metrics_small_example():
    """★ 2위, 다른 정답 1위, 못 찾은 정답 1개."""
    s = score(_res(C, A), [Gold({A}, True), Gold({C}), Gold({D})])
    assert (s["star_rank"], s["first_rank"]) == (2, 1)
    assert (s["hit1"], s["hit3"], s["mrr_star"], s["mrr"]) == (0.0, 1.0, 0.5, 1.0)
    assert s["recall10"] == pytest.approx(2 / 3)
    dcg = 1 + 2 / math.log2(3)
    ideal = 2 + 1 / math.log2(3) + 1 / math.log2(4)
    assert s["ndcg10"] == pytest.approx(dcg / ideal)


def test_perfect_order_scores_one():
    s = score(_res(A, C), [Gold({C}), Gold({A}, True)])
    assert s["hit1"] == s["hit3"] == s["mrr_star"] == s["recall10"] == 1.0
    assert s["ndcg10"] == pytest.approx(1.0)


def test_star_boundaries():
    others = [f"bizinfo:X{i}" for i in range(10)]
    star = [Gold({A}, True)]
    assert score(_res(*others[:2], A), star)["hit3"] == 1.0
    assert score(_res(*others[:3], A), star)["hit3"] == 0.0
    eleventh = score(_res(*others, A), star)
    assert eleventh["star_rank"] is None and eleventh["mrr_star"] == 0.0


def test_missing_star_is_excluded_from_star_metrics():
    no_star = {"id": "K2", **score(_res(C), [Gold({C})])}
    assert no_star["hit1"] is None and no_star["recall10"] == 1.0
    hit = {"id": "K1", **score(_res(A), [Gold({A}, True)])}
    assert summarize([hit, no_star])["K"]["hit1"] == 1.0


def test_summary_by_type_and_range():
    good = score(_res(A), [Gold({A}, True)])
    bad = score(_res(D), [Gold({A}, True)])
    one = summarize([{"id": "K1", **good}, {"id": "S1", **bad}])
    assert (one["all"]["hit1"], one["K"]["hit1"], one["S"]["hit1"]) == (0.5, 1.0, 0.0)
    two = summarize([{"id": "K1", **good}, {"id": "S1", **good}])
    agg = aggregate([one, two])
    assert agg["all"]["hit1"] == {"mean": 0.75, "min": 0.5, "max": 1.0}
