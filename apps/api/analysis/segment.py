"""③ 구간 분류 (FR-ANA-06, TC-ANA-02·03, DATA_MODEL 6-4).

1. 파일 이름으로 파일의 기본 유형을 정한다 (공고문 첨부 = notice)
2. 파일 안에서 `[별지 1]`·`<붙임 2>` 같은 머리줄마다 새 구간을 시작하고,
   머리줄 근처 낱말로 유형을 정한다
3. 낱말로 정하지 못한 구간만 LLM_SMALL에 묻는다 (analysis_segment)
4. 공고문 안 양식과 내용이 같은 별도 서식 파일이 있으면
   별도 파일을 대표로 두고 공고문 쪽에 duplicate_of
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from schemas.analysis_v1 import SegmentGuess, SegmentType

# 머리줄: 줄 앞(표 칸 포함)에 괄호로 감싼 별지·붙임·서식 표시, 또는 "별지 제N호".
# 공고문 끝의 첨부 목록("붙임 1. 사업계획서 1부")은 괄호가 없어 머리줄로 보지 않는다.
_HEADING = re.compile(
    r"^(?:\|\s*)?(?:"
    r"[\[［【<〈《]\s*(?:별지|붙임|별첨|첨부|서식|양식)[^\]］】>〉》]{0,20}[\]］】>〉》]"
    r"|별지\s*제?\s*\d+\s*호?)"
)
MIN_SEGMENT_LINES = 5  # 이보다 짧은 구간은 앞 구간에 붙인다 (목록 줄 오인 방지)
_VARIANT = re.compile(r"[(（]\s*([^()（）]{1,20}?용)\s*[)）]")

# (유형, 낱말 패턴). 앞의 것이 우선
_TYPE_WORDS: list[tuple[SegmentType, re.Pattern[str]]] = [
    ("plan_template", re.compile(r"사업\s*계획서|사업\s*수행\s*계획서|창업\s*계획서")),
    ("evaluation_table", re.compile(r"평가\s*(표|지표|기준표)|심사\s*(표|기준표)|배점표")),
    ("application_form", re.compile(r"신청서|참가\s*신청|지원\s*신청서")),
    ("pledge", re.compile(r"서약서|확약서|각서|확인서")),
    ("consent", re.compile(r"동의서")),
    ("faq", re.compile(r"FAQ|질의\s*응답|자주\s*묻는")),
    ("guideline", re.compile(r"지침|요령|규정|매뉴얼|안내서|가이드")),
    ("notice", re.compile(r"공고")),
]
_LOOKAHEAD = 3  # 머리줄 다음 몇 줄까지 낱말을 본다
DUPLICATE_RATIO = 0.6
_MAX_COMPARE_CHARS = 4000

Classifier = Callable[[str, list[str]], Awaitable[SegmentGuess]]


@dataclass
class Segment:
    file_id: int
    start: int  # 1부터, 포함
    end: int  # 포함
    type: SegmentType
    variant: str | None = None
    duplicate_of: dict[str, Any] | None = None
    ambiguous: bool = False
    heading: str = ""

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"lines": [self.start, self.end], "type": self.type}
        if self.variant:
            out["variant"] = self.variant
        if self.duplicate_of:
            out["duplicate_of"] = self.duplicate_of
        return out


@dataclass
class FileDoc:
    file_id: int
    name: str
    kind: str  # notice / file (수집 기준)
    lines: list[str]
    segments: list[Segment] = field(default_factory=list)


def type_from_words(text: str) -> SegmentType | None:
    for t, pattern in _TYPE_WORDS:
        if pattern.search(text):
            return t
    return None


def file_type(name: str, kind: str) -> SegmentType:
    if kind == "notice":
        return "notice"
    return type_from_words(name) or "other"


def variant_of(text: str) -> str | None:
    m = _VARIANT.search(text)
    return m.group(1).strip() if m else None


def split_by_rules(doc: FileDoc) -> list[Segment]:
    base = file_type(doc.name, doc.kind)
    starts: list[int] = []
    for i, line in enumerate(doc.lines, start=1):
        if i > 1 and _HEADING.match(line):
            starts.append(i)
    # 너무 짧은 구간은 머리줄 오인으로 보고 앞 구간에 붙인다
    kept: list[int] = []
    for i, st in enumerate(starts):
        nxt = starts[i + 1] if i + 1 < len(starts) else len(doc.lines) + 1
        if nxt - st >= MIN_SEGMENT_LINES:
            kept.append(st)
    starts = kept
    segments: list[Segment] = []
    bounds = [1, *starts, len(doc.lines) + 1]
    for idx in range(len(bounds) - 1):
        start, end = bounds[idx], bounds[idx + 1] - 1
        if end < start:
            continue
        head = " ".join(doc.lines[start - 1 : min(end, start - 1 + _LOOKAHEAD)])
        if idx == 0:
            # 파일 첫 구간: 파일 유형. 양식 파일이면 제목에서 variant
            t: SegmentType | None = base
            if base == "other":
                t = type_from_words(head)
            seg = Segment(doc.file_id, start, end, t or "other", variant_of(head), heading=head)
            seg.ambiguous = t is None
        else:
            t = type_from_words(head)
            seg = Segment(doc.file_id, start, end, t or "other", variant_of(head), heading=head)
            seg.ambiguous = t is None
        segments.append(seg)
    return segments


def _text(doc: FileDoc, seg: Segment) -> str:
    body = "".join(doc.lines[seg.start - 1 : seg.end])
    return re.sub(r"[\s|¦]+", "", body)[:_MAX_COMPARE_CHARS]


def mark_duplicates(docs: list[FileDoc]) -> None:
    """공고문(또는 여러 양식이 든 파일) 안 양식 ↔ 별도 서식 파일: 별도 파일을 대표로."""
    standalone = [
        (d, s)
        for d in docs
        if len(d.segments) == 1
        for s in d.segments
        if s.type in ("plan_template", "application_form", "evaluation_table")
    ]
    for d in docs:
        if len(d.segments) < 2:
            continue
        for seg in d.segments:
            if seg.type not in ("plan_template", "application_form", "evaluation_table"):
                continue
            mine = _text(d, seg)
            for other_doc, other in standalone:
                if other_doc.file_id == d.file_id or other.type != seg.type:
                    continue
                ratio = SequenceMatcher(None, mine, _text(other_doc, other), autojunk=False).ratio()
                if ratio >= DUPLICATE_RATIO:
                    seg.duplicate_of = {
                        "file_id": other_doc.file_id,
                        "lines": [other.start, other.end],
                    }
                    if not other.variant and seg.variant:
                        other.variant = seg.variant
                    break


async def segment_files(docs: list[FileDoc], classify: Classifier | None) -> None:
    for d in docs:
        d.segments = split_by_rules(d)
        for seg in d.segments:
            if seg.ambiguous and classify is not None:
                head = d.lines[seg.start - 1 : min(seg.end, seg.start + 24)]
                guess = await classify(d.name, head)
                seg.type = guess.type
                seg.variant = seg.variant or guess.variant
                seg.ambiguous = False
    mark_duplicates(docs)
