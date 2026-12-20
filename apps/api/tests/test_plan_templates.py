"""양식 결정·기본 양식·빠진 입력 (FR-PLN-01·02·13, TC-PLN-01~03)."""

import json
from pathlib import Path

from plans.templates import (
    CUSTOM_BASE_KEYS,
    DEFAULT_TEMPLATES,
    build_sections,
    missing_inputs,
    resolve_template,
)
from schemas.analysis_v1 import AnnouncementAnalysisRow, BudgetRule, RequiredInput, TemplateSection
from schemas.plans import SectionDraft

FIXTURES = Path(__file__).parent / "fixtures"


def _analysis(**overrides) -> AnnouncementAnalysisRow:
    raw = json.loads((FIXTURES / "analysis-example-128244.json").read_text(encoding="utf-8"))
    return AnnouncementAnalysisRow.model_validate({**raw, **overrides})


def test_designated_uses_variant_from_eligibility():
    t = resolve_template(_analysis(), variant_name="예비창업자용")
    assert (t.source, t.ref, t.variant, t.default_notice) == (
        "designated",
        "5122",
        "예비창업자용",
        False,
    )
    assert [s.key for s in t.sections] == ["s1", "s2", "s3", "s4"]


def test_designated_falls_back_to_first_variant():
    t = resolve_template(_analysis(), variant_name=None)
    assert t.variant == "예비창업자용"


def test_default_template_is_psst_with_notice():
    """TC-PLN-02: 양식 없는 창업 공고 → psst + 기본 양식 안내."""
    t = resolve_template(
        _analysis(
            template_source="default", template_ref=None, template_sections={"status": "not_found"}
        ),
        variant_name=None,
    )
    assert (t.source, t.ref, t.default_notice, t.blocked_reason) == ("default", "psst", True, None)
    assert t.sections == DEFAULT_TEMPLATES["psst"]


def test_blocked_returns_reason_without_sections():
    t = resolve_template(
        _analysis(
            template_source="blocked",
            blocked_reason="parse_failed",
            template_sections={"status": "not_found"},
        ),
        variant_name=None,
    )
    assert (t.source, t.blocked_reason, t.sections) == ("blocked", "parse_failed", [])


def test_psst_sections_have_budget_and_no_official_points():
    sections = DEFAULT_TEMPLATES["psst"]
    assert sum(1 for s in sections if s.budget) == 1
    assert all(not s.official_criteria for s in sections)


def test_missing_inputs_tc_pln_03():
    """TC-PLN-03: 비어 있는 profile 키와 공고 전용 키만 묻는다."""
    sections = [
        TemplateSection(
            key="s5",
            title="팀 구성",
            required_inputs=[
                RequiredInput(key="founder_career", label="대표자 주요 경력", scope="profile"),
                RequiredInput(
                    key="hiring_plan_in_term", label="협약 기간 내 채용 계획", scope="announcement"
                ),
                RequiredInput(key="item_name", label="창업 아이템명", scope="profile"),
            ],
        )
    ]
    missing = missing_inputs(
        sections, plan_info={"item_name": "재고관리 SaaS", "founder_career": ""}, inputs={}
    )
    assert [(m.key, m.section, m.scope) for m in missing] == [
        ("founder_career", "s5", "profile"),
        ("hiring_plan_in_term", "s5", "plan"),
    ]
    assert (
        missing_inputs(
            sections,
            plan_info={"item_name": "x", "founder_career": "y"},
            inputs={"hiring_plan_in_term": "z"},
        )
        == []
    )


def test_budget_section_requires_total_key():
    sections = [
        TemplateSection(key="s2", title="사업비", budget=BudgetRule(total_key="budget_total"))
    ]
    assert [m.key for m in missing_inputs(sections, plan_info={}, inputs={})] == ["budget_total"]


# ---- 목차 직접 입력·편집 (FR-PLN-27) ----


def _drafts(*rows):
    return [SectionDraft.model_validate(r) for r in rows]


def test_custom_sections_ask_base_inputs_and_budget():
    """양식 없이 입력한 목차: 새 섹션은 기본 질문 세트, 사업비 섹션은 총액·항목을 묻는다."""
    sections, edited = build_sections(
        [],
        _drafts(
            {"title": "사업 개요", "max_chars": 800},
            {"title": "예산 계획", "guidance": "항목별 금액", "budget": True},
        ),
        blind=True,
    )
    assert [s.key for s in sections] == ["u1", "u2"] and edited
    assert all(s.blind for s in sections)
    assert sections[1].budget == BudgetRule(total_key="budget_total")
    keys = {m.key for m in missing_inputs(sections, {}, {})}
    assert keys == {*CUSTOM_BASE_KEYS, "budget_total", "budget"}


def test_edited_sections_keep_original_inputs_and_criteria():
    """공고 목차를 고치면: 남긴 섹션(key 같음)은 원래 입력·평가 항목 유지, 새 섹션만 기본 세트."""
    original = resolve_template(_analysis(), "예비창업자용").sections
    s1 = original[0]
    sections, edited = build_sections(
        original,
        _drafts({"key": s1.key, "title": "고친 제목"}, {"title": "새 섹션"}),
        blind=False,
    )
    assert edited and [s.key for s in sections] == [s1.key, "u1"]
    assert sections[0].required_inputs == s1.required_inputs
    assert sections[0].official_criteria == s1.official_criteria
    assert {r.key for r in sections[1].required_inputs} == set(CUSTOM_BASE_KEYS)


def test_unchanged_sections_are_not_edited():
    original = resolve_template(_analysis(), "예비창업자용").sections
    drafts = _drafts(
        *[
            {
                "key": s.key,
                "title": s.title,
                "guidance": s.guidance,
                "max_chars": s.max_chars,
                "budget": s.budget is not None,
            }
            for s in original
        ]
    )
    _, edited = build_sections(original, drafts, blind=any(s.blind for s in original))
    assert not edited


def test_section_draft_limits():
    """섹션 제목 60자·지침 500자·분량 100~10,000자 (Q17)."""
    import pytest
    from pydantic import ValidationError

    for bad in (
        {"title": ""},
        {"title": "가" * 61},
        {"title": "a", "guidance": "가" * 501},
        {"title": "a", "max_chars": 99},
        {"title": "a", "max_chars": 10_001},
    ):
        with pytest.raises(ValidationError):
            SectionDraft.model_validate(bad)
