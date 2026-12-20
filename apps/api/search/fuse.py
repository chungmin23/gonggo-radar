"""RRF로 합치기와 중복 묶기 (FR-SRC-07, TRD 4-2 6단계, TC-SRC-03·10).

- score = Σ 1 / (60 + rank). 한쪽에만 있으면 그쪽 항만.
- duplicate_of가 있는 K-Startup 행은 연결된 기업마당 행에 합친다. 묶음 점수는 둘 중 큰 값,
  순위 정보(match)도 그 행의 것. 기업마당 행이 결과에 없으면 K-Startup 행이 대표로 남는다.
"""

from __future__ import annotations

from dataclasses import dataclass

RRF_K = 60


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
