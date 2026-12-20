"""허용 사실·숫자 추출 (FR-PLN-18)."""

from decimal import Decimal

import pytest

from plans.facts import build_facts, extract_numbers, find_unknown_numbers


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("총 5,000만 원", Decimal("50000000"), "won"),
        ("연 매출 30억", Decimal("3000000000"), "won"),
        ("1억 2천만원", Decimal("120000000"), "won"),
        ("48,000,000원", Decimal("48000000"), "won"),
        ("연 30% 성장", Decimal("30"), "percent"),
        ("직원 12명", Decimal("12"), "count"),
        ("3.5배", Decimal("3.5"), "count"),
    ],
)
def test_extract_numbers_normalizes_units(text, value, unit):
    nums = extract_numbers(text)
    assert [(n.value, n.unit) for n in nums] == [(value, unit)]


def test_extract_numbers_skips_years_and_list_numbering():
    text = "1. 2027년 상반기 출시\n2) 2026. 3월 시제품"
    assert extract_numbers(text) == []


def test_build_facts_collects_numbers_from_all_sources():
    facts = build_facts(
        company={"name": "에이랩", "employee_count": 3, "annual_revenue": None},
        plan_info={
            "item_name": "재고관리 SaaS",
            "budget_total": 50_000_000,
            "budget": [
                {"item": "개발", "amount": 30_000_000},
                {"item": "마케팅", "amount": 20_000_000},
            ],
            "target_market_size": "국내 소상공인 재고관리 시장 1,200억 원 (2025, 통계청)",
        },
        inputs={"hiring_plan_in_term": "협약 기간 내 2명 채용"},
        announcement={"amount": "최대 1억 원"},
    )
    values = facts.number_values
    for v in ["3", "50000000", "30000000", "20000000", "120000000000", "2", "100000000"]:
        assert Decimal(v) in values
    assert facts.names == {"에이랩"}


def test_build_facts_names_include_founder():
    facts = build_facts(company={"name": "에이랩"}, plan_info={"founder_name": "김민수"})
    assert facts.names == {"에이랩", "김민수"}


def test_percent_needs_percent_fact():
    """직원 50명이 있다고 '점유율 50%'가 근거 있는 숫자가 되지는 않는다. %는 % 사실과만 맞춘다."""
    facts = build_facts(
        company={"name": "에이랩", "employee_count": 50},
        plan_info={"problem": "재구매율 40%에 머무름"},
    )
    found = find_unknown_numbers("점유율 50% 달성, 재구매율 40%를 높인다", facts)
    assert [u.text for u in found] == ["50%"]


def test_unknown_numbers_tc_pln_04():
    """TC-PLN-04: 허용 사실에 없는 '연 매출 30억'은 unknown_number."""
    facts = build_facts(company={"name": "에이랩", "annual_revenue": 120_000_000}, plan_info={})
    found = find_unknown_numbers(
        "현재 연 매출 1억 2천만 원이며, 3년 내 연 매출 30억을 목표로 한다", facts
    )
    assert [(u.text, u.normalized) for u in found] == [("30억", "3000000000원")]
