"""생성·개선 프롬프트 (FR-PLN-03, TRD 4-6 generate·improve)."""

from plans.prompts import WRITE_SYSTEM, generate_messages, improve_messages
from plans.repo import criteria_list
from schemas.analysis_v1 import OfficialCriterionRef, TemplateSection

OUTLINE = [
    TemplateSection(key="s1", title="창업 아이템 개요", guidance="아이템 요약"),
    TemplateSection(key="s2", title="문제 인식", guidance="고객의 문제"),
    TemplateSection(key="s3", title="실현 가능성", guidance="해결 방법과 일정"),
]


def test_generate_prompt_shows_whole_outline_and_current_section():
    """섹션을 따로 써도 같은 계획서의 다른 섹션을 알고 내용이 겹치거나 어긋나지 않게 한다."""
    user = generate_messages(OUTLINE[1], {}, OUTLINE, [])[1]["content"]
    assert "## 계획서 목차" in user
    assert all(s.title in user for s in OUTLINE)
    assert "2. 문제 인식 ← 지금 쓰는 섹션" in user


def test_improve_prompt_keeps_outline():
    user = improve_messages(OUTLINE[2], {}, "본문", [], [], OUTLINE, [])[1]["content"]
    assert "3. 실현 가능성 ← 지금 쓰는 섹션" in user


def test_write_system_tells_sections_to_stay_consistent():
    assert "계획서 목차" in WRITE_SYSTEM


CRITERIA = [
    {
        "id": "c1",
        "name": "사업목표 및 전략",
        "points": 30.0,
        "description": "KPI 적절성",
        "stage": "서면",
    },
    {"id": "c2", "name": "구축 능력", "points": 50.0, "description": None, "stage": "서면"},
]


def test_prompt_shows_whole_criteria_and_marks_linked_items():
    """작성 AI도 공고 평가표 전체를 본다. 이 섹션에 연결된 항목은 표시 (FR-PLN-05, Q19·Q20)."""
    section = OUTLINE[0].model_copy(
        update={"official_criteria": [OfficialCriterionRef(id="c2", name="구축 능력", points=50)]}
    )
    user = generate_messages(section, {}, OUTLINE, CRITERIA)[1]["content"]
    assert "## 공고 평가표" in user
    assert "[c1] 사업목표 및 전략 (30점) · 서면: KPI 적절성" in user
    assert "[c2] 구축 능력 (50점) · 서면 ← 이 섹션 평가 항목" in user
    improve = improve_messages(section, {}, "본문", [], [], OUTLINE, CRITERIA)[1]["content"]
    assert "← 이 섹션 평가 항목" in improve


def test_prompt_without_criteria_has_no_block():
    assert "공고 평가표" not in generate_messages(OUTLINE[0], {}, OUTLINE, [])[1]["content"]


def test_criteria_list_flattens_stages():
    raw = {
        "status": "found",
        "value": {
            "stages": [
                {
                    "name": "서면",
                    "order": 1,
                    "items": [{"id": "c1", "name": "사업목표", "points": 30, "description": "d"}],
                }
            ]
        },
    }
    assert criteria_list(raw) == [
        {"id": "c1", "name": "사업목표", "points": 30, "description": "d", "stage": "서면"}
    ]
    assert criteria_list({"status": "not_found"}) == [] and criteria_list(None) == []
