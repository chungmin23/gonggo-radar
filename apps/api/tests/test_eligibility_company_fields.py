"""기업 칸 추가: 기업 규모·소재지 시군구·대표자 거주지 (FR-ELG-02·06, FR-CO-01).

근거: eval/company-fields.md, 12/19 A 현황 공유 ②.

컬럼(company_size, region_sigungu, founder_region, founder_sigungu)은 A의 마이그레이션으로
추가된다. 판정은 순수 함수라 컬럼이 없을 때(값 없음)는 '모름'으로 처리된다.
"""

import pytest

from analysis.verify import VerifyReport, normalize_rules
from eligibility.compare import area_matches
from shared.ksic import COMPANY_SIZES, REGIONS, normalize_area
from shared.sigungu import SIGUNGU
from tests.test_analysis_extract import _rule
from tests.test_eligibility_engine import A_SA, B_SA, analysis, cond, judge


def _add(*rules):
    def mutate(raw):
        raw["eligibility_rules"]["root"]["items"].extend(rules)

    return mutate


def _r(rid, field, op, value, **kw):
    return {
        "id": rid,
        "kind": "eligibility",
        "field": field,
        "op": op,
        "value": value,
        "text": rid,
        "evidence": [],
        **kw,
    }


# ---- 시군구 표 (행정표준코드 2026-11-25) ----


def test_sigungu_table_covers_17_regions():
    assert tuple(SIGUNGU) == REGIONS
    assert SIGUNGU["세종"] == ()  # 시군구 없음
    assert len(SIGUNGU["서울"]) == 25 and len(SIGUNGU["경기"]) == 31
    assert SIGUNGU["광주"] == ("동구", "서구", "남구", "북구", "광산구")  # 통합시에서 나눔
    assert "순천시" in SIGUNGU["전남"] and "경주시" in SIGUNGU["경북"]
    assert "수원시" in SIGUNGU["경기"] and "장안구" not in SIGUNGU["경기"]  # 일반구 → 상위 시


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("경상북도 경주시", "경북 경주시"),
        ("경주시", "경북 경주시"),
        ("경주", "경북 경주시"),
        ("경기도 수원시 장안구", "경기 수원시"),
        ("세종특별자치시", "세종"),
        ("대구 동구", "대구 동구"),
        ("서울", "서울"),
        ("전국", "전국"),
        ("중구", None),  # 여러 시도에 있어 모름
        ("서울 없는구", None),
    ],
)
def test_normalize_area(text, expected):
    assert normalize_area(text) == expected


# ---- 비교 ----


@pytest.mark.parametrize(
    ("actual", "expected", "result"),
    [
        ("경북 경주시", ["경북 경주시"], True),
        ("경북 포항시", ["경북 경주시"], False),
        ("경북", ["경북 경주시"], None),  # 시군구 모름 → 모름 (아니오 아님)
        ("경기", ["경북 경주시"], False),  # 시도가 다르면 시군구 몰라도 아니오
        ("경북 경주시", ["경북"], True),  # 시도 조건은 시군구와 무관
        ("대구 동구", ["대구 동구", "대구 북구"], True),
        ("서울", ["전국"], True),
    ],
)
def test_area_matches(actual, expected, result):
    assert area_matches("in", actual, expected) is result
    assert area_matches("not_in", actual, expected) is (None if result is None else not result)


def test_area_matches_unknown_company_value():
    assert area_matches("in", None, ["서울"]) is None


# ---- 판정 ----

SGG_RULE = _r("r20", "region", "in", ["대구 동구"])


def test_sigungu_rule_asks_sigungu_when_sido_known():
    company = {**B_SA, "region": "대구"}
    c = cond(judge(company, analysis(_add(SGG_RULE))), "r20")
    assert (c.status, c.reason) == ("unknown", "missing_info")
    assert (c.question.target, c.question.key, c.question.input) == (
        "column",
        "region_sigungu",
        "select",
    )
    assert c.question.options == list(SIGUNGU["대구"])

    assert (
        cond(judge({**company, "region_sigungu": "동구"}, analysis(_add(SGG_RULE))), "r20").status
        == "met"
    )
    assert (
        cond(judge({**company, "region_sigungu": "북구"}, analysis(_add(SGG_RULE))), "r20").status
        == "unmet"
    )


def test_sigungu_rule_asks_sido_first_and_other_sido_is_unmet():
    q = cond(judge({**B_SA, "region": None}, analysis(_add(SGG_RULE))), "r20").question
    assert (q.key, q.options) == ("region", list(REGIONS))
    assert cond(judge(B_SA, analysis(_add(SGG_RULE))), "r20").status == "unmet"  # 서울


def test_founder_region_is_separate_from_business_region():
    """경주 신골든: 사업장이 아니라 대표자 주민등록 주소 (eval/gold PBLN_000000000128437)."""
    rule = _r("r21", "founder_region", "in", ["경북 경주시"])
    a = analysis(_add(rule))
    q = cond(judge(A_SA, a), "r21").question
    assert (q.target, q.key) == ("column", "founder_region")
    lives = {**A_SA, "founder_region": "경북", "founder_sigungu": "경주시"}
    assert cond(judge(lives, a), "r21").status == "met"  # 사업장(경기)과 무관
    assert cond(judge({**lives, "founder_sigungu": "포항시"}, a), "r21").status == "unmet"


def test_founder_region_remedy_with_sigungu_plan():
    """협약일까지 경주로 전입 계획이 있으면 보완 가능. 계획 값은 원문 표기도 받는다."""
    rule = _r(
        "r21",
        "founder_region",
        "in",
        ["경북 경주시"],
        remediable=True,
        remediation={"text": "협약일 기준", "deadline_type": "before_agreement"},
    )
    company = {
        **A_SA,
        "founder_region": "경기",
        "planned_changes": [{"field": "founder_region", "value": "경상북도 경주시", "by": None}],
    }
    c = cond(judge(company, analysis(_add(rule))), "r21")
    assert c.status == "remediable" and c.remediation.deadline_unclear
    moving_elsewhere = {
        **company,
        "planned_changes": [{"field": "founder_region", "value": "서울", "by": None}],
    }
    assert cond(judge(moving_elsewhere, analysis(_add(rule))), "r21").status == "unmet"


def test_company_size():
    sme = _r("r22", "company_size", "in", ["micro", "small", "medium"])
    a = analysis(_add(sme))
    q = cond(judge(B_SA, a), "r22").question
    assert (q.key, q.options) == ("company_size", list(COMPANY_SIZES))
    assert cond(judge({**B_SA, "company_size": "medium"}, a), "r22").status == "met"
    assert cond(judge({**B_SA, "company_size": "midsize"}, a), "r22").status == "unmet"


# ---- 추출 결과 정규화 ----


def test_normalize_new_fields():
    def rule(rid, field, value):
        return {**_rule(rid, rid, "q"), "field": field, "op": "in", "value": value}

    root = {
        "op": "AND",
        "items": [
            rule("r1", "region", ["경상북도 경주시"]),
            rule("r2", "founder_region", ["경주시"]),
            rule("r3", "company_size", ["micro", "small", "medium"]),
            rule("r4", "company_size", ["중견기업"]),
            rule("r5", "region", ["중구"]),
        ],
    }
    report = VerifyReport()
    normalize_rules(root, report)
    r = {x["id"]: x for x in root["items"]}
    assert r["r1"]["value"] == ["경북 경주시"]
    assert r["r2"]["field"] == "founder_region" and r["r2"]["value"] == ["경북 경주시"]
    assert r["r3"]["value"] == ["micro", "small", "medium"]
    assert r["r4"]["field"] == "custom"  # 코드가 아닌 값 → 직접 확인 조건
    assert r["r5"]["field"] == "custom"  # 시도를 알 수 없는 시군구
    assert len(report.downgraded) == 2
