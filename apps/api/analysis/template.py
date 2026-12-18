"""⑥ 양식 결정 (FR-ANA-11, TRD 4-4: designated → guideline → default → blocked).

양식 파일을 읽지 못했으면 blocked(parse_failed)로 두고 기본 양식을 자동 적용하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from analysis.segment import FileDoc, file_type
from schemas.analysis_v1 import TemplateSections

DEFAULT_TEMPLATE = "psst"  # plans/templates의 기본 양식 키


@dataclass(frozen=True)
class TemplateDecision:
    sections: TemplateSections
    source: str  # designated / guideline / default / blocked
    ref: str | None
    blocked_reason: str | None


def decide(
    extracted: TemplateSections | None,
    plan_required: bool | None,
    docs: list[FileDoc],
    failed_files: list[dict[str, Any]],
) -> TemplateDecision:
    plan_segments = [
        (d, s) for d in docs for s in d.segments if s.type == "plan_template" and not s.duplicate_of
    ]
    has_sections = bool(
        extracted and extracted.status == "found" and any(v.sections for v in extracted.variants)
    )
    if has_sections:
        assert extracted is not None
        used = _files_cited(extracted)
        template_files = [d.file_id for d, _ in plan_segments if d.file_id in used]
        if template_files:
            return TemplateDecision(extracted, "designated", str(template_files[0]), None)
        return TemplateDecision(extracted, "guideline", None, None)

    # 양식 파일이 실패했으면 차단 (기본 양식 자동 적용 금지)
    if any(file_type(f["name"], f["kind"]) == "plan_template" for f in failed_files) or (
        plan_segments and not has_sections and extracted is None
    ):
        return TemplateDecision(_empty("unavailable"), "blocked", None, "parse_failed")
    if plan_required is False:
        return TemplateDecision(_empty("not_applicable"), "blocked", None, "no_plan_required")
    return TemplateDecision(_empty("not_found"), "default", DEFAULT_TEMPLATE, None)


def _empty(status: str) -> TemplateSections:
    return TemplateSections(status=status, variants=[], required_inputs=[])  # type: ignore[arg-type]


def _files_cited(ts: TemplateSections) -> set[int]:
    return {ev.file_id for v in ts.variants for s in v.sections for ev in s.evidence}
