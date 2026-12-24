"""RRF로 합치기와 중복 묶기 (FR-SRC-07, TRD 4-2 6단계, TC-SRC-03·10).

- score = Σ 1 / (60 + rank). 한쪽에만 있으면 그쪽 항만.
- duplicate_of가 있는 K-Startup 행은 연결된 기업마당 행에 합친다. 묶음 점수는 둘 중 큰 값,
  순위 정보(match)도 그 행의 것. 기업마당 행이 결과에 없으면 K-Startup 행이 대표로 남는다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

RRF_K = 60
# 분야가 맞는 공고의 가산점 (실험용 SEARCH_SOFT_CATEGORY). 한 검색에서 1등일 때 받는 점수의 1/4.
# 두 검색에서 모두 10등쯤인 공고가 1등과 비슷해지는 크기다
CATEGORY_BONUS = 0.25 / (RRF_K + 1)


@dataclass
class Fused:
    id: int
    score: float
    keyword_rank: int | None
    vector_rank: int | None


def rrf(keyword_ids: list[int], vector_ids: list[int], k: int = RRF_K) -> list[Fused]:
    kr = {i: r for r, i in enumerate(keyword_ids, 1)}
    vr = {i: r for r, i in enumerate(vector_ids, 1)}
    out = []
    for i in dict.fromkeys(keyword_ids + vector_ids):
        s = (1 / (k + kr[i]) if i in kr else 0.0) + (1 / (k + vr[i]) if i in vr else 0.0)
        out.append(Fused(i, s, kr.get(i), vr.get(i)))
    out.sort(key=lambda f: (-f.score, min(f.keyword_rank or 10**6, f.vector_rank or 10**6)))
    return out


def boost_category(
    fused: list[Fused], category_of: dict[int, str | None], wanted: set[str], bonus: float
) -> list[Fused]:
    """분야가 맞는 공고에 점수를 더해 다시 줄 세운다. 빼는 공고는 없다."""
    out = [
        replace(f, score=f.score + (bonus if category_of.get(f.id) in wanted else 0.0))
        for f in fused
    ]
    out.sort(key=lambda f: -f.score)  # 동점은 원래 순서 그대로
    return out


def group_duplicates(fused: list[Fused], duplicate_of: dict[int, int | None]) -> list[Fused]:
    """duplicate_of: 결과 id → 연결된 기업마당 id (없으면 None)."""
    present = {f.id for f in fused}
    best: dict[int, Fused] = {}
    order: list[int] = []
    for f in fused:
        target = duplicate_of.get(f.id)
        key = target if target in present else f.id
        if key not in best:
            order.append(key)
            best[key] = Fused(key, f.score, f.keyword_rank, f.vector_rank)
        elif f.score > best[key].score:
            best[key] = Fused(key, f.score, f.keyword_rank, f.vector_rank)
    groups = [best[k] for k in order]
    groups.sort(key=lambda g: -g.score)
    return groups
