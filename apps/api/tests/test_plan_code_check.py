"""필수 조건 코드 검증 (FR-PLN-04, FR-PLN-18)."""

from plans.code_check import run_code_checks
from plans.facts import build_facts
from schemas.analysis_v1 import BudgetRule, TemplateSection

FACTS = build_facts(
    company={"name": "에이랩", "employee_count": 3},
    plan_info={"founder_name": "김민수", "budget_total": 50_000_000},
)


def _section(**kw) -> TemplateSection:
    return TemplateSection(key="s3", title="실현 가능성", **kw)


def _by_check(checks):
    return {c.check: c for c in checks}


def test_missing_when_text_blank():
    checks = _by_check(run_code_checks(_section(), "  \n", FACTS))
    assert not checks["missing"].ok


def test_length_counts_spaces_against_max_chars():
    checks = _by_check(run_code_checks(_section(max_chars=10), "가 나 다 라 마 바", FACTS))
    assert checks["length"].ok is False
    assert (checks["length"].value, checks["length"].limit) == (11, 10)


def test_length_skipped_without_limit():
    assert "length" not in _by_check(run_code_checks(_section(), "본문", FACTS))


def test_budget_sum_tc_pln_05():
    """TC-PLN-05: 항목 합 4,800만 원, 총액 5,000만 원 → budget_sum 실패."""
    text = (
        "사업비 집행 계획은 다음과 같다.\n"
        "| 항목 | 금액 |\n|---|---|\n"
        "| 외주 개발비 | 3,000만 원 |\n"
        "| 마케팅비 | 1,800만 원 |\n"
        "| 합계 | 5,000만 원 |\n"
    )
    checks = _by_check(
        run_code_checks(_section(budget=BudgetRule(total_key="budget_total")), text, FACTS)
    )
    c = checks["budget_sum"]
    assert (c.ok, c.value, c.expected) == (False, 48_000_000, 50_000_000)


def test_budget_sum_reads_total_saved_as_text():
    """예전에 글자로 저장된 총액("50000000")도 검사한다. 전에는 조용히 건너뜀."""
    facts = build_facts(company={"name": "에이랩"}, plan_info={"budget_total": "50,000,000"})
    text = "- 외주 개발비: 3,000만 원\n- 마케팅비: 1,800만 원"
    checks = _by_check(
        run_code_checks(_section(budget=BudgetRule(total_key="budget_total")), text, facts)
    )
    assert (checks["budget_sum"].ok, checks["budget_sum"].expected) == (False, 50_000_000)


def test_budget_sum_ok_with_bullets():
    text = "- 외주 개발비: 3,000만 원\n- 마케팅비: 2,000만 원\n총 사업비 5,000만 원"
    checks = _by_check(
        run_code_checks(_section(budget=BudgetRule(total_key="budget_total")), text, FACTS)
    )
    assert checks["budget_sum"].ok


def test_budget_sum_ignores_bullet_sentences_when_table_exists_tc_pln_05():
    """plan-v4 개조식 본문: 표가 있으면 표 행만 더한다. 전에는 '- 월 20,000원 구독'까지 더해
    50,020,000원 ≠ 50,000,000원으로 실패 (eval plan-v4-style 사례 1)."""
    text = (
        "- 개발·사업화 일정: 협약 6개월 안에 시제품을 완성하고 시범 매장 10곳을 운영한다.\n"
        "- 사업화는 매장당 월 20,000원 구독으로 추진하며 첫 달은 무료로 제공한다.\n"
        "| 외주 개발비 | 30,000,000원 |\n"
        "| 마케팅비 | 12,000,000원 |\n"
        "| 재료비 | 8,000,000원 |\n"
        "| 합계 | 50,000,000원 |\n"
    )
    checks = _by_check(
        run_code_checks(_section(budget=BudgetRule(total_key="budget_total")), text, FACTS)
    )
    assert (checks["budget_sum"].ok, checks["budget_sum"].value) == (True, 50_000_000)


def test_budget_sum_reads_amounts_without_won():
    """머리글이 '금액(원)'이고 칸에는 숫자만 있어도 합계를 계산한다. 전에는 0원으로 실패."""
    text = (
        "| 항목 | 금액(원) |\n|---|---|\n"
        "| 외주 개발비 | 30,000,000 |\n"
        "| 마케팅비 | 20,000,000 |\n"
        "| 합계 | 50,000,000 |\n"
    )
    checks = _by_check(
        run_code_checks(_section(budget=BudgetRule(total_key="budget_total")), text, FACTS)
    )
    assert (checks["budget_sum"].ok, checks["budget_sum"].value) == (True, 50_000_000)


def test_budget_sum_skips_row_number_column():
    """표 앞의 순번 칸(1, 2)은 금액이 아니다."""
    text = "| 1 | 외주 개발비 | 30,000,000 |\n| 2 | 마케팅비 | 20,000,000 |"
    checks = _by_check(
        run_code_checks(_section(budget=BudgetRule(total_key="budget_total")), text, FACTS)
    )
    assert checks["budget_sum"].ok


def test_blind_reports_company_and_founder_names():
    text = "에이랩의 대표 김민수는 10년간 유통업에 종사했다."
    checks = _by_check(run_code_checks(_section(blind=True), text, FACTS))
    assert checks["blind"].ok is False
    assert sorted(checks["blind"].found) == ["김민수", "에이랩"]


def test_blind_skipped_when_section_not_blind():
    assert "blind" not in _by_check(run_code_checks(_section(), "에이랩", FACTS))


def test_unknown_number_flags_numbers_outside_facts():
    checks = _by_check(run_code_checks(_section(), "직원 3명, 고객사 120곳 확보", FACTS))
    c = checks["unknown_number"]
    assert not c.ok
    assert [n.normalized for n in c.numbers] == ["120"]


def test_style_structure_fails_on_long_prose_line_fr_pln_04():
    prose = "본 기업은 동네 마트의 재고 관리 문제를 해결한다. " * 12  # 줄글 한 줄 300자 초과
    c = _by_check(run_code_checks(_section(), prose, FACTS))["style_structure"]
    assert (c.ok, c.value, c.limit) == (False, 1, 300)


def test_style_structure_passes_bullets_and_short_lines():
    long_item = "- " + "가" * 400  # 개조식 줄은 길어도 줄글로 보지 않음
    text = f"핵심: 재고 확인 시간을 줄인다.\n{long_item}\n1. 점주 인터뷰\n| 항목 | 금액 |"
    assert _by_check(run_code_checks(_section(), text, FACTS))["style_structure"].ok


def test_kpi_needs_number_with_unit():
    checks = _by_check(run_code_checks(_section(), "고객을 크게 늘리겠다. 2027년까지 추진", FACTS))
    assert (checks["kpi"].ok, checks["kpi"].value) == (False, 0)
    checks = _by_check(run_code_checks(_section(), "협약 기간 내 고객사 15곳 확보", FACTS))
    assert (checks["kpi"].ok, checks["kpi"].value) == (True, 1)


def test_advisory_checks_skipped_when_text_blank():
    checks = _by_check(run_code_checks(_section(), "  ", FACTS))
    assert "style_structure" not in checks and "kpi" not in checks
