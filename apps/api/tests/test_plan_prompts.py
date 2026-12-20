"""생성·개선 프롬프트 (FR-PLN-03, TRD 4-6 generate·improve)."""

from plans.prompts import WRITE_SYSTEM, generate_messages, improve_messages
from schemas.analysis_v1 import TemplateSection

OUTLINE = [
    TemplateSection(key="s1", title="창업 아이템 개요", guidance="아이템 요약"),
    TemplateSection(key="s2", title="문제 인식", guidance="고객의 문제"),
    TemplateSection(key="s3", title="실현 가능성", guidance="해결 방법과 일정"),
]


def test_generate_prompt_shows_whole_outline_and_current_section():
    """섹션을 따로 써도 같은 계획서의 다른 섹션을 알고 내용이 겹치거나 어긋나지 않게 한다."""
    user = generate_messages(OUTLINE[1], {}, OUTLINE)[1]["content"]
    assert "## 계획서 목차" in user
    assert all(s.title in user for s in OUTLINE)
    assert "2. 문제 인식 ← 지금 쓰는 섹션" in user


def test_improve_prompt_keeps_outline():
    user = improve_messages(OUTLINE[2], {}, "본문", [], [], OUTLINE)[1]["content"]
    assert "3. 실현 가능성 ← 지금 쓰는 섹션" in user


def test_write_system_tells_sections_to_stay_consistent():
    assert "계획서 목차" in WRITE_SYSTEM
