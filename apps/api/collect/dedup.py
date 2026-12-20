"""두 출처 중복 연결 (FR-COL-04, TRD 4-1 4단계, TC-COL-05·06).

규칙 (명세): K-Startup 공고와 **마감일이 같은** 기업마당 공고 중 **제목 유사도 ≥ 0.75** →
K-Startup 행의 `duplicate_of`에 기업마당 공고 id를 기록한다. 행은 지우지 않는다.

명세에 없는 세부는 "애매하면 묶지 않는다"로 정했다.
- 제목 유사도: pg_trgm과 같은 방식의 3-gram 자카드 유사도. 비교 전에 제목을 정규화한다
  (대괄호 지역 태그·괄호·연도·"공고/모집" 같은 상투어·특수문자·공백 정리).
- 차수("1차", "2차")가 양쪽에 있는데 다르면 다른 공고로 본다.
- 두 공고의 지역이 모두 있고(전국 아님) 겹치지 않으면 다른 공고로 본다.
  예: 전국 사업 "청년일자리도약장려금"을 서울·충북 운영기관이 따로 올린 공고 (마감일이 같아도 다름).
- 마감일이 없는(null) 공고는 비교하지 않는다 (마감일 일치를 확인할 수 없음).
- 기준을 넘는 후보가 여럿이고 1·2위 점수 차가 AMBIGUOUS_GAP 미만이면 연결하지 않는다.
- 이미 연결된 K-Startup 행은 다시 판단하지 않는다 (연결을 지우지 않음).
  → 여러 번 돌려도 결과가 같다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

THRESHOLD = 0.75  # FR-COL-04
AMBIGUOUS_GAP = 0.05
NEAR_MISS = 0.6  # 보고용: 마감일은 같고 유사도가 이 값 이상 기준 미만인 후보

_BRACKETS = re.compile(r"\[[^\]]*\]|【[^】]*】|<[^>]*>|\([^)]*\)|（[^）]*）|「|」|『|』")
_YEAR = re.compile(r"(?:19|20)\d{2}\s*(?:년도|년)?")
_ROUND = re.compile(r"(\d+)\s*차(?!년)")
_STOPWORDS = re.compile(
    r"(?:추가\s*)?(?:재\s*)?(?:모집\s*)?(?:공고|모집|안내|알림|공모)(?:\s*\(?(?:재|수정|연장)\)?)?"
)
_NON_WORD = re.compile(r"[^0-9A-Za-z가-힣]+")


def normalize_title(title: str) -> str:
    t = _BRACKETS.sub(" ", title or "")
    t = _YEAR.sub(" ", t)
    t = _ROUND.sub(" ", t)
    t = _STOPWORDS.sub(" ", t)
    t = _NON_WORD.sub(" ", t)
    return " ".join(t.lower().split())


def regions_conflict(a: list[str] | None, b: list[str] | None) -> bool:
    """둘 다 지역이 있고, 어느 쪽도 전국이 아니고, 겹치지 않으면 True."""
    if not a or not b or "전국" in a or "전국" in b:
        return False
    return not set(a) & set(b)


def rounds(title: str) -> set[str]:
    """제목의 차수 ("2차" → "2"). 괄호 안도 본다."""
    return set(_ROUND.findall(title or ""))


def _trigrams(text: str) -> set[str]:
    """pg_trgm과 같은 방식: 단어마다 앞 공백 2개·뒤 공백 1개를 붙여 3글자씩."""
    grams: set[str] = set()
    for word in text.split():
        padded = f"  {word} "
        grams.update(padded[i : i + 3] for i in range(len(padded) - 2))
    return grams


def title_similarity(a: str, b: str) -> float:
    ga, gb = _trigrams(normalize_title(a)), _trigrams(normalize_title(b))
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


@dataclass
class Candidate:
    kstartup_id: int
    bizinfo_id: int
    score: float


@dataclass
class DedupResult:
    linked: list[Candidate] = field(default_factory=list)  # 이번에 새로 연결
    ambiguous: list[list[Candidate]] = field(default_factory=list)  # 후보가 여럿이라 보류
    near_misses: list[Candidate] = field(default_factory=list)  # 마감일 같고 유사도만 조금 모자람
    already_linked: int = 0


def find_links(rows: list[dict[str, Any]]) -> DedupResult:
    """rows: announcements의 id, source, title, region, apply_end(문자열/날짜), duplicate_of."""
    by_end: dict[Any, list[dict[str, Any]]] = {}
    for r in rows:
        if r["source"] == "bizinfo" and r.get("apply_end"):
            by_end.setdefault(str(r["apply_end"]), []).append(r)

    out = DedupResult()
    for k in rows:
        if k["source"] != "kstartup":
            continue
        if k.get("duplicate_of"):
            out.already_linked += 1
            continue
        if not k.get("apply_end"):
            continue
        scored = []
        for b in by_end.get(str(k["apply_end"]), []):
            rk, rb = rounds(k["title"]), rounds(b["title"])
            if rk and rb and rk != rb:
                continue
            if regions_conflict(k.get("region"), b.get("region")):
                continue
            scored.append(Candidate(k["id"], b["id"], title_similarity(k["title"], b["title"])))
        scored.sort(key=lambda c: c.score, reverse=True)
        passing = [c for c in scored if c.score >= THRESHOLD]
        if not passing:
            if scored and scored[0].score >= NEAR_MISS:
                out.near_misses.append(scored[0])
            continue
        if len(passing) > 1 and passing[0].score - passing[1].score < AMBIGUOUS_GAP:
            out.ambiguous.append(passing)
            continue
        out.linked.append(passing[0])
    return out


class DedupRepo(Protocol):
    def dedup_rows(self) -> list[dict[str, Any]]: ...
    def set_duplicate_of(self, kstartup_id: int, bizinfo_id: int) -> None: ...


def link_duplicates(repo: DedupRepo) -> DedupResult:
    """수집 4단계. 새로 연결한 수 = len(result.linked) → collect_runs.duplicates_linked."""
    result = find_links(repo.dedup_rows())
    for c in result.linked:
        repo.set_duplicate_of(c.kstartup_id, c.bizinfo_id)
    return result
