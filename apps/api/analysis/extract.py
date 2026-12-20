"""④ 그룹별 추출 (FR-ANA-07·13·14, API_SPEC 10-5).

그룹마다 관련 구간만 모아 줄마다 [file_id:line]을 붙이고 구분자로 감싸 LLM_MAIN에 보낸다.
입력 우선순위: 공고문 > 시행지침 > 그 밖의 파일.
분량을 넘으면 낮은 쪽부터 잘라내고 warnings에 남긴다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from analysis.parsers.pdf import PAGE_MARK
from analysis.prompts import COMMON, GROUP_PROMPTS, PROMPT_VERSION, SEGMENT_SYSTEM
from analysis.segment import FileDoc
from llm.client import CallContext
from schemas.analysis_v1 import (
    ExtractBasic,
    ExtractDocuments,
    ExtractEligibility,
    ExtractEvaluation,
    ExtractTemplate,
    SegmentGuess,
)
from schemas.common import unverified_extraction

GROUPS = ("basic", "eligibility", "evaluation", "template", "documents")
OUTPUT_MODELS: dict[str, type[BaseModel]] = {
    "basic": ExtractBasic,
    "eligibility": ExtractEligibility,
    "evaluation": ExtractEvaluation,
    "template": ExtractTemplate,
    "documents": ExtractDocuments,
}
# 그룹별로 넣을 구간 유형 (앞일수록 우선)
GROUP_TYPES: dict[str, tuple[str, ...]] = {
    "basic": ("notice", "guideline", "faq"),
    "eligibility": ("notice", "guideline", "faq", "application_form"),
    "evaluation": ("notice", "evaluation_table", "guideline"),
    "template": ("plan_template", "notice", "guideline"),
    "documents": ("notice", "application_form", "guideline"),
}
MAX_INPUT_CHARS = 60_000  # 그룹당 (Luna 기준 약 3만 토큰)
_GUIDELINE_REF = re.compile(
    r"(시행\s*)?지침\s*(을|를|에)?\s*(참조|참고|따름|따른다|준용)|세부\s*내용은\s*.*지침"
)


@dataclass
class GroupInput:
    group: str
    text: str
    file_ids: set[int] = field(default_factory=set)
    truncated: bool = False

    @property
    def empty(self) -> bool:
        return not self.file_ids


def guideline_referenced(docs: list[FileDoc]) -> bool:
    for d in docs:
        for seg in d.segments:
            if seg.type != "notice":
                continue
            body = "\n".join(d.lines[seg.start - 1 : seg.end])
            if _GUIDELINE_REF.search(body):
                return True
    return False


def build_input(group: str, docs: list[FileDoc], include_guideline: bool) -> GroupInput:
    types = [t for t in GROUP_TYPES[group] if include_guideline or t != "guideline"]
    chunks: list[tuple[int, int, str]] = []  # (우선순위, file_id, 글)
    for d in docs:
        for seg in d.segments:
            if seg.type not in types or seg.duplicate_of:
                continue
            lines = [
                f"[{d.file_id}:{n}] {d.lines[n - 1]}"
                for n in range(seg.start, seg.end + 1)
                if d.lines[n - 1] and not PAGE_MARK.match(d.lines[n - 1])
            ]
            if not lines:
                continue
            label = seg.type + (f" · {seg.variant}" if seg.variant else "")
            header = f"=== 파일 {d.file_id} 「{d.name}」 {seg.start}~{seg.end}줄 ({label}) ==="
            chunks.append((types.index(seg.type), d.file_id, header + "\n" + "\n".join(lines)))
    chunks.sort(key=lambda c: c[0])
    out = GroupInput(group, "")
    used = 0
    parts: list[str] = []
    for _, fid, text in chunks:
        if used + len(text) > MAX_INPUT_CHARS:
            room = MAX_INPUT_CHARS - used
            if room > 2000:  # 의미 있는 만큼 남았으면 앞부분만
                parts.append(text[:room].rsplit("\n", 1)[0])
                out.file_ids.add(fid)
            out.truncated = True
            break
        parts.append(text)
        out.file_ids.add(fid)
        used += len(text)
    out.text = "\n\n".join(parts)
    return out


def messages(
    group: str,
    inp: GroupInput,
    extra: str | None = None,
    feedback: str | None = None,
    note: str | None = None,
) -> list[dict[str, Any]]:
    user = f"<document>\n{inp.text}\n</document>"
    if extra:
        user += f"\n\n{extra}"
    if feedback:
        user += (
            "\n\n[다시 추출] 이전 답의 다음 근거가 문서에서 그대로 찾아지지 않았다. "
            "문서에 실제로 있는 줄만 근거로 쓰고, 근거를 찾을 수 없는 값은 빼라.\n" + feedback
        )
    if note:  # 근거 말고 빠진 내용을 다시 뽑게 할 때 (예: 제외 조건 누락)
        user += "\n\n[다시 추출] " + note
    return [
        {"role": "system", "content": COMMON + "\n" + GROUP_PROMPTS[group]},
        {"role": "user", "content": user},
    ]


async def extract_group(
    llm: Any,
    model: str,
    group: str,
    inp: GroupInput,
    ctx: CallContext,
    *,
    extra: str | None = None,
    feedback: str | None = None,
    note: str | None = None,
) -> BaseModel:
    with unverified_extraction():  # 근거 없는 found는 거부하지 않고 근거 검증에 맡김 (N12)
        return await llm.chat_structured(
            purpose="analysis_reextract" if (feedback or note) else "analysis_extract",
            model=model,
            messages=messages(group, inp, extra, feedback, note),
            response_model=OUTPUT_MODELS[group],
            ctx=ctx,
        )


def criteria_hint(evaluation: ExtractEvaluation | None) -> str:
    """양식 추출에 넘길 평가 항목 목록 (섹션 ↔ 평가 항목 연결용)."""
    if evaluation is None or evaluation.evaluation_criteria.value is None:
        return "[평가 항목]\n(없음)"
    lines = ["[평가 항목]"]
    for stage in evaluation.evaluation_criteria.value.stages:
        for item in stage.items:
            pts = f" ({item.points:g}점)" if item.points is not None else ""
            lines.append(f"- id={item.id} name={item.name}{pts} [{stage.name}]")
    return "\n".join(lines)


async def classify_segment(
    llm: Any, model: str, ctx: CallContext, name: str, head: list[str]
) -> SegmentGuess:
    body = "\n".join(head)
    return await llm.chat_structured(
        purpose="analysis_segment",
        model=model,
        messages=[
            {"role": "system", "content": SEGMENT_SYSTEM},
            {"role": "user", "content": f"파일 이름: {name}\n<document>\n{body}\n</document>"},
        ],
        response_model=SegmentGuess,
        ctx=ctx,
    )


__all__ = ["GROUPS", "PROMPT_VERSION", "build_input", "extract_group", "classify_segment"]
