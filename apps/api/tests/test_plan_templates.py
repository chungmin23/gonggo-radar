"""양식 결정·기본 양식·빠진 입력 (FR-PLN-01·02·13, TC-PLN-01~03)."""

import json
from pathlib import Path

from plans.templates import DEFAULT_TEMPLATES, missing_inputs, resolve_template
from schemas.analysis_v1 import AnnouncementAnalysisRow, BudgetRule, RequiredInput, TemplateSection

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
