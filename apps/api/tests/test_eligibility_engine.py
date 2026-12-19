"""자격 판정 엔진 (FR-ELG-02~06·08~12·15; TC-ELG-01~08·11). 예시 분석 + 시드 A사·B사."""

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from eligibility.compare import matches
from eligibility.derive import business_age_years, full_age
from eligibility.engine import evaluate
from eligibility.refdate import reference_date
from schemas.analysis_v1 import AnnouncementAnalysisRow, ReferenceDate

FIXTURES = Path(__file__).parent / "fixtures"
RAW = json.loads((FIXTURES / "analysis-example-128244.json").read_text("utf-8"))
ANNOUNCEMENT = {"id": 128244, "apply_start": "2026-12-20", "apply_end": "2027-01-15"}
TODAY = date(2026, 12, 18)

# supabase/seed.sql 과 같은 값
A_SA = {
    "name": "A사",
    "is_pre_founder": True,
    "founded_at": None,
    "founder_birth": "1997-03-10",
    "business_status": None,
    "region": "경기",
    "annual_revenue": 0,
    "employee_count": 1,
    "industry_ksic": "J",
    "extra_fields": {},
    "planned_changes": [{"field": "region", "value": "서울", "by": "2027-02-28"}],
    "answers": {},
}
B_SA = {
    "name": "B사",
    "is_pre_founder": False,
    "founded_at": "2017-06-01",
    "founder_birth": "1974-05-02",
    "business_status": "operating",
    "region": "서울",
    "annual_revenue": 8_500_000_000,
    "employee_count": 40,
    "industry_ksic": "C",
    "extra_fields": {"business_type": "corporation", "tax_delinquent": False},
    "planned_changes": [],
    "answers": {},
}


def analysis(mutate=None) -> AnnouncementAnalysisRow:
    raw = copy.deepcopy(RAW)
    if mutate:
        mutate(raw)
    return AnnouncementAnalysisRow.model_validate(raw)


def judge(company, a=None, ann=ANNOUNCEMENT):
    return evaluate(a or analysis(), ann, company, company_id=1, today=TODAY)


def cond(result, rule_id):
    return next(c for c in result.conditions if c.rule_id == rule_id)


def test_tc_elg_01_a_sa_remediable_region_b_sa_unmet():
    a = judge(A_SA)
    assert cond(a, "r3").status == "remediable"
    assert cond(a, "r3").remediation.plan.value == "서울"
    assert a.groups[0].status == "met"
    assert a.overall == "unknown"  # 체납 모름(r4) + 정성(r5)

    b = judge(B_SA)
    assert cond(b, "r2").status == "unmet"  # 업력 9년 > 3년
    assert b.groups[0].status == "unmet"  # 예비창업자도 아님
    assert b.overall == "unmet"


def test_pre_founder_business_age_is_zero():
    """TRD 4-5 ②: 예비창업자는 업력 0."""
    assert cond(judge(A_SA), "r2").status == "met"


def test_tc_elg_02_age_before_birthday():
    assert full_age(date(1997, 12, 25), date(2026, 12, 20)) == 28
    assert full_age(date(1997, 12, 20), date(2026, 12, 20)) == 29


def test_business_age_is_fractional():
    """'3년 이내': 3년 반은 넘는다."""
    assert business_age_years(date(2023, 6, 20), date(2026, 12, 20)) == pytest.approx(3.5, abs=0.01)
    assert matches("lte", business_age_years(date(2023, 12, 21), date(2026, 12, 20)), 3) is True


def test_tc_elg_03_unknown_value_is_not_no():
    def revenue_rule(raw):
        raw["eligibility_rules"]["root"]["items"].append(
            {
                "id": "r9",
                "kind": "eligibility",
                "field": "annual_revenue",
                "op": "lte",
                "value": 1_000_000_000,
                "unit": "won",
                "text": "매출 10억 이하",
                "evidence": [],
            }
        )

    company = {**B_SA, "annual_revenue": None}
    r9 = cond(judge(company, analysis(revenue_rule)), "r9")
    assert (r9.status, r9.reason) == ("unknown", "missing_info")
    assert r9.question.target == "column" and r9.question.key == "annual_revenue"


def _region_remediation(deadline_type, deadline):
    def mutate(raw):
        r3 = raw["eligibility_rules"]["root"]["items"][1]
        r3["remediation"] = {
            "text": "이전 시 인정",
            "deadline_type": deadline_type,
            "deadline": deadline,
        }

    return mutate


def test_tc_elg_04_remedy_deadline():
    company = {
        **A_SA,
        "planned_changes": [{"field": "region", "value": "서울", "by": "2027-04-01"}],
    }
    late = cond(judge(company, analysis(_region_remediation("date", "2027-03-31"))), "r3")
    assert late.status == "unmet"
    unclear = cond(judge(company, analysis(_region_remediation("before_agreement", None))), "r3")
    assert unclear.status == "remediable" and unclear.remediation.deadline_unclear is True


def test_remedy_without_plan_asks_for_plan():
    r3 = cond(judge({**A_SA, "planned_changes": []}), "r3")
    assert (r3.status, r3.reason) == ("unknown", "missing_info")
    assert r3.question.target == "planned_changes" and r3.question.key == "region"


def test_plan_that_does_not_fix_condition_is_unmet():
    company = {
        **A_SA,
        "planned_changes": [{"field": "region", "value": "부산", "by": "2027-01-01"}],
    }
    assert cond(judge(company), "r3").status == "unmet"


def _industry_rule(value):
    def mutate(raw):
        raw["eligibility_rules"]["root"]["items"].append(
            {
                "id": "r8",
                "kind": "eligibility",
                "field": "industry",
                "op": "in",
                "value": value,
                "text": "업종",
                "evidence": [],
            }
        )

    return mutate


def test_tc_elg_05_industry():
    assert cond(judge(A_SA, analysis(_industry_rule(["C"]))), "r8").status == "unmet"  # J ≠ C
    bad = cond(judge(A_SA, analysis(_industry_rule(["제조업"]))), "r8")
    assert (bad.status, bad.reason) == ("unknown", "ambiguous")


def test_tc_elg_06_reference_date_falls_back_to_deadline():
    on, source = reference_date(ReferenceDate(type="not_found"), ANNOUNCEMENT, TODAY)
    assert (on, source) == (date(2027, 1, 15), "deadline")
    on, source = reference_date(ReferenceDate(type="not_found"), {"id": 1}, TODAY)
    assert (on, source) == (TODAY, "today")
    result = judge(A_SA)
    assert (str(result.reference_date.value), result.reference_date.source) == (
        "2026-12-20",
        "notice_date",
    )


def test_tc_elg_07_extra_fields_answer_is_reused():
    """체납 '없음' 답이 extra_fields에 저장되면 같은 키 조건이 있는 다른 공고에서 질문 없이 met."""
    first = judge(A_SA)
    assert any(q.key == "tax_delinquent" and q.target == "extra_fields" for q in first.questions)
    answered = {**A_SA, "extra_fields": {"tax_delinquent": False}}
    other = judge(answered, ann={**ANNOUNCEMENT, "id": 999})
    assert cond(other, "r4").status == "met"
    assert not any(q.key == "tax_delinquent" for q in other.questions)


def test_exclusion_applies_means_unmet():
    company = {**B_SA, "extra_fields": {"tax_delinquent": True}}
    assert cond(judge(company), "r4").status == "unmet"


def test_tc_elg_08_deterministic():
    results = [judge(A_SA).model_dump() for _ in range(3)]
    assert results[0] == results[1] == results[2]


def test_qualitative_is_unknown_without_opinion():
    r5 = cond(judge(A_SA), "r5")
    assert (r5.status, r5.reason, r5.opinion) == ("unknown", "qualitative", None)


def test_answers_for_keyless_custom_are_per_announcement():
    def keyless(raw):
        raw["eligibility_rules"]["root"]["items"].append(
            {
                "id": "r7",
                "kind": "exclusion",
                "field": "custom",
                "text": "중복 수혜",
                "evidence": [],
            }
        )

    a = analysis(keyless)
    asked = cond(judge(A_SA, a), "r7")
    assert asked.question.target == "answers" and asked.question.key == "r7"
    answered = {
        **A_SA,
        "answers": {"128244": {"r7": {"answer": False, "answered_at": "2026-12-18"}}},
    }
    assert cond(judge(answered, a), "r7").status == "met"  # 제외 사유에 해당하지 않음
    assert (
        cond(judge(answered, a, {**ANNOUNCEMENT, "id": 1}), "r7").status == "unknown"
    )  # 다른 공고엔 안 씀


def test_tc_elg_11_template_variant():
    assert judge(A_SA).template_variant.name == "예비창업자용"
    assert judge(B_SA).template_variant.name == "초기창업자용"
    assert judge({**A_SA, "is_pre_founder": None}).template_variant is None


def test_preferences_do_not_affect_overall():
    venture = {
        **B_SA,
        "extra_fields": {
            **B_SA["extra_fields"],
            "certifications": ["venture"],
            "founder_gender": "female",
        },
    }
    prefs = {p.text: p.applies for p in judge(venture).preferences}
    assert prefs == {"여성 대표 기업 가점 2점": True, "벤처기업 인증 보유 가점 1점": True}
    assert judge(venture).overall == judge(B_SA).overall
    assert {p.applies for p in judge(A_SA).preferences} == {None}


def test_questions_inside_satisfied_or_group_are_skipped():
    company = {**A_SA, "is_pre_founder": True}
    result = judge(company)
    assert [q.rule_id for q in result.questions] == ["r4"]


def test_no_rules_found_is_unknown_not_met():
    def none(raw):
        raw["eligibility_rules"] = {"status": "not_found"}

    assert judge(A_SA, analysis(none)).overall == "unknown"


def test_or_group_takes_best_status():
    """FR-ELG-04: 예비창업자는 아니지만(불충족) 업력 2년(충족) → OR 묶음은 충족."""
    young = {**B_SA, "founded_at": "2024-12-01"}
    result = judge(young)
    assert (cond(result, "r1").status, cond(result, "r2").status) == ("unmet", "met")
    assert result.groups[0].status == "met"


def test_pre_founder_is_not_suspended_or_closed():
    """예비창업자는 개업 전: '휴·폐업 제외'엔 해당 안 함(met), '영업 중' 요구엔 불충족."""

    def status_rules(raw):
        raw["eligibility_rules"]["root"]["items"] += [
            {
                "id": "r8",
                "kind": "exclusion",
                "field": "business_status",
                "op": "in",
                "value": ["suspended", "closed"],
                "text": "휴·폐업 제외",
                "evidence": [],
            },
            {
                "id": "r9",
                "kind": "eligibility",
                "field": "business_status",
                "op": "eq",
                "value": "operating",
                "text": "영업 중",
                "evidence": [],
            },
        ]

    result = judge(A_SA, analysis(status_rules))
    assert (cond(result, "r8").status, cond(result, "r9").status) == ("met", "unmet")
    unknown = judge({**A_SA, "is_pre_founder": None}, analysis(status_rules))
    assert cond(unknown, "r8").reason == "missing_info"
