"""계획서 생성·개선·평가 프롬프트 (TRD 6-1: 프롬프트를 고칠 때 같은 커밋에서 버전을 올린다).

- 생성·개선에는 허용 사실만 넣는다 (TRD 5장 '계획서 사실').
- 평가에는 섹션 본문과 기준만 넣는다. 생성 프롬프트·허용 사실·기업 정보는 넣지 않는다 (NFR-PLN-03).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from plans.rubric import RUBRIC_CRITERIA, RUBRIC_LABELS, RUBRIC_POINTS, load_examples
from schemas.analysis_v1 import OfficialCriterionRef, TemplateSection
from schemas.plans import CodeCheck, RubricGrade

PROMPT_VERSION = "plan-v2"  # v2: 작성·개선에 계획서 목차 추가 (섹션 간 일관성)

_TEXT_DIR = Path(__file__).parent / "prompt_text"

Messages = list[dict[str, str]]

WRITE_SYSTEM = (_TEXT_DIR / "write_system.md").read_text(encoding="utf-8")

EVAL_SYSTEM = (_TEXT_DIR / "evaluate_system.md").read_text(encoding="utf-8")


def _section_spec(section: TemplateSection) -> dict[str, Any]:
    return {
        "title": section.title,
        "guidance": section.guidance,
        "max_chars": section.max_chars,
        "blind": section.blind,
        "budget": section.budget.model_dump() if section.budget else None,
    }


def _json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1, default=str)


def _outline(section: TemplateSection, outline: list[TemplateSection]) -> str:
    """섹션은 따로 쓰므로 계획서 전체 목차와 지금 섹션의 위치를 알려 준다 (섹션 간 일관성)."""
    lines = [
        f"{i}. {s.title}{' ← 지금 쓰는 섹션' if s.key == section.key else ''}"
        f"{f' — {s.guidance}' if s.guidance else ''}"
        for i, s in enumerate(outline, start=1)
    ]
    return "## 계획서 목차\n" + "\n".join(lines)


def generate_messages(
    section: TemplateSection, facts: dict[str, Any], outline: list[TemplateSection]
) -> Messages:
    user = (
        f"{_outline(section, outline)}\n\n"
        f"## 섹션\n{_json(_section_spec(section))}\n\n## 허용 사실\n{_json(facts)}"
    )
    return [{"role": "system", "content": WRITE_SYSTEM}, {"role": "user", "content": user}]


def improve_messages(
    section: TemplateSection,
    facts: dict[str, Any],
    text: str,
    rubric: list[RubricGrade],
    failed_checks: list[CodeCheck],
    outline: list[TemplateSection],
) -> Messages:
    feedback = [
        {"항목": RUBRIC_LABELS[g.item], "등급": g.grade, "이유": g.reason, "제안": g.suggestion}
        for g in rubric
        if g.grade < 3
    ]
    checks = [c.model_dump(exclude_defaults=True) for c in failed_checks]
    user = (
        f"{_outline(section, outline)}\n\n"
        f"## 섹션\n{_json(_section_spec(section))}\n\n## 허용 사실\n{_json(facts)}\n\n"
        f"## 지금 본문\n{text}\n\n## 평가 피드백\n{_json(feedback)}\n\n"
        f"## 자동 검증 실패\n{_json(checks)}\n\n"
        "피드백과 검증 실패를 반영해 본문 전체를 다시 쓰세요. "
        "unknown_number에 나온 숫자는 허용 사실에 없으므로 빼거나 needs_info로 돌립니다."
    )
    return [{"role": "system", "content": WRITE_SYSTEM}, {"role": "user", "content": user}]


def _rubric_block() -> str:
    lines = [
        f"- {item} ({RUBRIC_LABELS[item]}, {RUBRIC_POINTS[item]}점): {RUBRIC_CRITERIA[item]}"
        for item in RUBRIC_POINTS
    ]
    examples = [f"- [{e.item} 등급 {e.grade}] {e.text}\n  → {e.reason}" for e in load_examples()]
    return "## 루브릭\n" + "\n".join(lines) + "\n\n## 등급 예시\n" + "\n".join(examples)


def evaluate_messages(
    section: TemplateSection, text: str, criteria: list[OfficialCriterionRef]
) -> Messages:
    official = [{"criterion_id": c.id, "name": c.name} for c in criteria]
    user = (
        f"## 섹션 제목\n{section.title}\n\n## 작성 지침\n{section.guidance or '(없음)'}\n\n"
        f"## 공식 평가 기준\n{_json(official) if official else '(없음: official은 빈 목록)'}\n\n"
        f"{_rubric_block()}\n\n## 섹션 본문\n{text}"
    )
    return [{"role": "system", "content": EVAL_SYSTEM}, {"role": "user", "content": user}]
