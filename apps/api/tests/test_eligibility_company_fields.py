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


def test_pre_founder_without_size_is_not_asked_size():
    """예비창업자가 규모를 '해당 없음'(null)으로 두면 다시 묻지 않는다 (E2E N7, FR-ELG-06)."""
    sme = _r("r22", "company_size", "in", ["micro", "small", "medium"])
    big_excluded = _r("r23", "company_size", "in", ["large"], kind="exclusion")
    non_sme_excluded = _r("r24", "company_size", "not_in", ["micro", "small"], kind="exclusion")
    a = analysis(_add(sme, big_excluded, non_sme_excluded))
    res = judge({**A_SA, "company_size": None}, a)

    elig = cond(res, "r22")  # 자격 조건: 예비창업자도 되는지는 사람이 확인
    assert (elig.status, elig.reason, elig.question) == ("unknown", "ambiguous", None)
    assert elig.company_value == "예비창업자 (기업 규모 해당 없음)"
    assert cond(res, "r23").status == "met"  # "대기업 제외"에는 해당하지 않음
    assert (cond(res, "r24").status, cond(res, "r24").reason) == ("unknown", "ambiguous")
    assert all(q.key != "company_size" for q in res.questions)


def test_size_still_asked_unless_pre_founder_without_size():
    sme = _r("r22", "company_size", "in", ["micro", "small", "medium"])
    a = analysis(_add(sme))
    unknown_founder = judge({**A_SA, "is_pre_founder": None, "company_size": None}, a)
    assert cond(unknown_founder, "r22").question.key == "company_size"  # 예비창업 여부 모름 → 질문
    existing = judge({**A_SA, "is_pre_founder": False, "company_size": None}, a)
    assert cond(existing, "r22").question.key == "company_size"  # 기존 기업인데 규모 모름 → 질문
    entered = judge({**A_SA, "company_size": "micro"}, a)  # 예비창업자도 규모를 넣었으면 그 값으로
    assert cond(entered, "r22").status == "met"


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


# ---- OR 묶음 오용 (E2E 12/20 N6) ----


def _or_group(*rules):
    def r(rid, field, value, kw=None):
        return {**_rule(rid, rid, "q"), "field": field, "op": "in", "value": value, **(kw or {})}

    root = {"op": "AND", "items": [{"id": "g1", "op": "OR", "rules": [r(*x) for x in rules]}]}
    report = VerifyReport()
    normalize_rules(root, report)
    return root, report


def test_or_of_different_requirements_is_split():
    """실제 사례 128437: '19~39세 그리고 경주 주민'을 '나이 OR 주소'로 뽑아 주소가 무시되던 것."""
    root, report = _or_group(
        ("r1", "founder_age", [19, 39], {"op": "between"}),
        ("r2", "founder_region", ["경상북도 경주시"]),
    )
    assert [x.get("rules") is None for x in root["items"]] == [True, True]  # 둘 다 최상위
    assert [x["field"] for x in root["items"]] == ["founder_age", "founder_region"]
    assert any("각각 따로 판정" in d for d in report.downgraded)


@pytest.mark.parametrize(
    "rules",
    [
        [("r1", "region", ["서울"]), ("r2", "region", ["경기"])],  # 같은 필드
        [  # 창업 단계끼리
            ("r1", "is_pre_founder", True, {"op": "eq"}),
            ("r2", "business_age_years", 3, {"op": "lte", "unit": "year"}),
        ],
    ],
)
def test_true_alternatives_stay_or(rules):
    root, report = _or_group(*rules)
    assert root["items"][0]["op"] == "OR" and len(root["items"][0]["rules"]) == 2
    assert not any("따로 판정" in d for d in report.downgraded)


def test_or_with_keyless_custom_stays_or():
    """팀 구성처럼 코드가 판단 못 하는 조건이 섞이면 그대로 (어차피 판단 불가)."""
    root, _ = _or_group(
        ("r1", "founder_age", [19, 39], {"op": "between"}),
        ("r2", "custom", None, {"op": None, "qualitative": True}),
    )
    assert root["items"][0]["op"] == "OR"


def test_stage_mixed_with_other_stays_or_with_warning():
    """'예비창업자 또는 3년 이내 소상공인'은 진짜 대안일 수 있어 OR로 두고 확인 경고만."""
    root, report = _or_group(
        ("r1", "is_pre_founder", True, {"op": "eq"}),
        ("r2", "company_size", ["micro"]),
    )
    assert root["items"][0]["op"] == "OR"
    assert any("원문 확인 필요" in d for d in report.downgraded)


def test_split_group_is_judged_strictly():
    """판정까지: 나이만 맞고 주소가 다르면 불충족 (예전엔 OR라 충족)."""
    root, _ = _or_group(
        ("r40", "founder_age", [19, 39], {"op": "between"}),
        ("r41", "founder_region", ["경북 경주시"]),
    )
    rules = [{**x, "evidence": []} for x in root["items"]]
    a = analysis(_add(*rules))
    company = {**A_SA, "founder_region": "경기"}
    assert cond(judge(company, a), "r40").status == "met"
    assert cond(judge(company, a), "r41").status == "unmet"


# ---- 신청 유형별 조건을 OR로 묶음 (E2E 12/20 N15) ----

_ADDRESS = ("founder_region", ["경북 경주시"], {"text": "개인 신청자는 주민등록상 주소지가 경주시"})
_TEAM = ("custom", None, {"op": None, "text": "팀 신청자는 팀원 50% 이상이 청년으로 구성"})


def test_or_of_applicant_type_conditions_is_split():
    """실제 사례 128437 (10차): '개인은 경주 주민' OR '팀은 팀원 절반 청년'으로 뽑혀,
    서울로 이전할 대표도 팀 조건(판단 불가) 때문에 묶음 전체가 판단 불가였다."""
    root, report = _or_group(("r50",) + _ADDRESS, ("r51",) + _TEAM)
    assert [x.get("rules") is None for x in root["items"]] == [True, True]
    assert any("신청 유형별 조건(개인·팀)" in d for d in report.downgraded)

    rules = [{**x, "evidence": []} for x in root["items"]]
    moving = {
        **A_SA,
        "founder_region": "경기",
        "planned_changes": [{"field": "founder_region", "value": "서울", "by": None}],
    }
    res = judge(moving, analysis(_add(*rules)))
    assert cond(res, "r50").status == "unmet" and res.overall == "unmet"  # 예전엔 unknown


@pytest.mark.parametrize(
    "texts",
    [
        ("개인 신청자는 경주시 거주", "개인은 만 39세 이하"),  # 같은 유형끼리
        ("컨소시엄 구성 신청", "1개사 단독 신청"),  # 유형을 고르는 진짜 대안 (스마트팜 128419)
        ("팀원 50% 이상 청년", "개인 신청자는 경주시 거주"),  # '팀원'은 유형이 아님
    ],
)
def test_applicant_type_split_needs_two_different_scopes(texts):
    root, report = _or_group(
        ("r1", "custom", None, {"op": None, "text": texts[0]}),
        ("r2", "custom", None, {"op": None, "text": texts[1]}),
    )
    assert root["items"][0]["op"] == "OR"
    assert not any("신청 유형별" in d for d in report.downgraded)


# ---- 협약일 기준 조건 (E2E 12/20 N9) ----


def _normalized(*rules, agreement_ref=False):
    root = {"op": "AND", "items": list(rules)}
    report = VerifyReport()
    normalize_rules(root, report, agreement_ref=agreement_ref)
    return {x["id"]: x for x in root["items"]}, report


def _area_rule(rid, field, value, quote, **kw):
    return {
        **_rule(rid, kw.pop("text", rid), quote),
        "field": field,
        "op": "in",
        "value": value,
        **kw,
    }


def test_agreement_date_quote_makes_changeable_rule_remediable():
    """실제 사례 128437 (v1.3): 근거에 협약일 기준이 있는데 remediable=false.
    전입 계획이 있어도 불충족으로 나옴."""
    r = _area_rule("r2", "founder_region", ["경주시"], "주민등록상 주소지가 경주시")
    r["evidence"].append(
        {"file_id": 1, "page": 2, "line": None, "quote": "(최종 합격자 협약일 기준)"}
    )
    rules, report = _normalized(r)
    assert rules["r2"]["remediable"] is True
    assert rules["r2"]["remediation"]["deadline_type"] == "before_agreement"
    assert rules["r2"]["remediation"]["deadline"] is None
    assert any("협약일 기준" in d for d in report.downgraded)


@pytest.mark.parametrize("text", ["협약 체결 전까지 서울 소재", "협약일 현재 서울에 사업장 소재"])
def test_agreement_wording_in_text(text):
    rules, _ = _normalized(_area_rule("r1", "region", ["서울"], "서울", text=text))
    assert rules["r1"]["remediable"] is True


def test_announcement_reference_date_agreement_applies_to_changeable_rules():
    rules, _ = _normalized(
        _area_rule("r1", "region", ["서울"], "서울 소재 기업"),
        {
            **_rule("r2", "대표자 19~39세", "19~39세"),
            "field": "founder_age",
            "op": "between",
            "value": [19, 39],
            "unit": "year",
        },
        agreement_ref=True,
    )
    assert rules["r1"]["remediable"] is True
    assert rules["r2"]["remediable"] is False  # 나이는 바꿀 수 없음


def test_no_agreement_wording_stays_unremediable():
    rules, report = _normalized(_area_rule("r1", "region", ["서울"], "공고일 현재 서울 소재 기업"))
    assert rules["r1"]["remediable"] is False and rules["r1"]["remediation"] is None
    assert not report.downgraded


def test_existing_remediation_is_kept():
    rem = {"text": "2027-01-31까지 이전", "deadline_type": "date", "deadline": "2027-01-31"}
    r = _area_rule("r1", "region", ["서울"], "협약일 기준 서울", remediable=True, remediation=rem)
    rules, report = _normalized(r)
    assert rules["r1"]["remediation"]["deadline_type"] == "date"
    assert not report.downgraded


def test_agreement_fix_then_judged_remediable_with_plan():
    """판정까지: 경기 거주 + 경주 전입 계획 → 보완 가능 (4차 E2E에선 불충족)."""
    r = _area_rule("r50", "founder_region", ["경주시"], "주민등록상 주소지가 경주시(협약일 기준)")
    rules, _ = _normalized(r)
    a = analysis(_add({**rules["r50"], "evidence": []}))
    company = {
        **A_SA,
        "founder_region": "경기",
        "planned_changes": [{"field": "founder_region", "value": "경상북도 경주시", "by": None}],
    }
    assert cond(judge(company, a), "r50").status == "remediable"
    assert cond(judge({**company, "planned_changes": []}, a), "r50").status == "unknown"


# ---- 기창업자만 대상인 조건 (E2E 12/20 N11) ----

_EXISTING_RULES = (
    # 5차 E2E 경주 공고에서 실제로 나온 모양
    _r(
        "r60",
        "custom",
        None,
        None,
        text="기창업자는 기존 사업을 협약 전까지 모두 폐업",
        remediable=True,
        remediation={
            "text": "협약 전까지 폐업",
            "deadline_type": "before_agreement",
            "deadline": None,
        },
    ),
    _r(
        "r61",
        "custom",
        None,
        None,
        kind="exclusion",
        text="기창업자가 기존과 동종·유사 사업을 사업장 이전만으로 신청하면 제외",
    ),
    _r(
        "r62",
        "custom",
        None,
        None,
        qualitative=True,
        text="기창업자는 기존 상호·유사상호 사용 불가",
    ),
    # 0-C E2E에서 나온 모양: 대상 한정이 빠진 business_status
    _r(
        "r63",
        "business_status",
        "eq",
        "closed",
        text="기창업자는 협약 체결 전까지 기존 사업 폐업",
        remediable=True,
        remediation={
            "text": "협약 전까지 폐업",
            "deadline_type": "before_agreement",
            "deadline": None,
        },
    ),
)


def test_existing_business_only_rules_are_met_for_pre_founder_without_questions():
    """N11: 예비창업자에게 '기창업자는 …' 조건을 묻지 않는다. 충족(해당 없음), 질문·의견 없음."""
    result = judge(A_SA, analysis(_add(*_EXISTING_RULES)))
    for rid in ("r60", "r61", "r62", "r63"):
        c = cond(result, rid)
        assert c.status == "met" and c.reason is None and c.question is None, rid
        assert c.company_value == "예비창업자 (기창업자 대상 조건 아님)"
    asked = {q.rule_id for q in result.questions}
    assert not asked & {"r60", "r61", "r62", "r63"}


def test_existing_business_only_rules_still_judged_for_existing_or_unknown():
    """기창업자·예비창업자 여부 모름이면 지금처럼 판정한다."""
    a = analysis(_add(*_EXISTING_RULES))
    b = judge(B_SA, a)
    assert cond(b, "r60").status == "unknown" and cond(b, "r60").question is not None
    assert cond(b, "r62").reason == "qualitative"
    assert cond(b, "r63").status == "unknown"  # 영업 중 + 폐업 계획 없음 → 계획 질문
    unknown = judge({**A_SA, "is_pre_founder": None}, a)
    assert cond(unknown, "r60").status == "unknown"


@pytest.mark.parametrize(
    "text",
    [
        "기창업자만 신청 가능",
        "기창업자에 한해 신청 가능",
        "재창업자는 폐업 후 1년 경과",
        "예비창업자는 사업자 없음",
    ],
)
def test_other_wordings_are_not_treated_as_existing_only(text):
    """'기창업자만'처럼 예비창업자를 막는 조건이나 다른 대상은 건드리지 않는다."""
    r = _r("r64", "custom", None, None, text=text)
    assert cond(judge(A_SA, analysis(_add(r))), "r64").status == "unknown"


def _ev_quote(quote):
    return [{"file_id": 1, "line": None, "page": 3, "quote": quote}]


def test_existing_only_detected_from_evidence_when_text_drops_subject():
    """N11-b: 6차 E2E 경주 r5 — 문구에서 '기창업자가'가 빠졌지만 원문은 대상으로 시작."""
    r = _r(
        "r65",
        "custom",
        None,
        None,
        kind="exclusion",
        qualitative=True,
        text="기존 사업과 동종·유사한 사업을 사업장만 이전해 신청하는 경우 제외",
        evidence=_ev_quote(
            "기창업자가 기존 사업과 동종 또는 유사한 사업을 사업장만 이전하여 신청하는"
        ),
    )
    a = analysis(_add(r))
    pre = cond(judge(A_SA, a), "r65")
    assert pre.status == "met" and pre.reason is None
    assert pre.company_value == "예비창업자 (기창업자 대상 조건 아님)"
    assert cond(judge(B_SA, a), "r65").reason == "qualitative"  # 기창업자는 그대로


@pytest.mark.parametrize(
    "quote",
    ["○ 기창업자는 업종과 관계없이 폐업", "※ 기창업자의 경우 폐업", "1. 기존 사업자는 폐업"],
)
def test_evidence_with_bullet_marks(quote):
    r = _r("r66", "custom", None, None, text="협약 전 기존 사업 폐업", evidence=_ev_quote(quote))
    assert cond(judge(A_SA, analysis(_add(r))), "r66").status == "met"


@pytest.mark.parametrize(
    "quote",
    [
        "기창업자만 신청 가능",
        "신청자 중 기창업자는 폐업",  # 대상으로 시작하지 않음
        "기창업자는 폐업, 예비창업자는 사업자 미등록",  # 대상이 섞인 인용
    ],
)
def test_evidence_not_existing_only(quote):
    r = _r("r67", "custom", None, None, text="사업자 상태 확인", evidence=_ev_quote(quote))
    assert cond(judge(A_SA, analysis(_add(r))), "r67").status == "unknown"


# ---- 대표자 칸에 다른 사람 조건 (E2E 12/20 N14) ----


def _age_rule(rid, text, quote):
    return _rule(rid, text, quote, field="founder_age", op="between", value=[19, 39], unit="year")


def test_worker_age_on_founder_field_is_downgraded():
    """N14: 7차 E2E 대구 동구.

    근로자 나이가 founder_age로 추출돼 52세 대표 기업이 극복 불가였다.
    """
    r = _age_rule(
        "r70", "기숙사 이용근로자 만 19세 이상 39세 이하", "청년기준 : 19세 이상 ~ 39세 이하"
    )
    rules, report = _normalized(r)
    assert rules["r70"]["field"] == "custom" and rules["r70"]["value"] is None
    assert any("대표자가 아닌 사람" in d for d in report.downgraded)
    # 판정까지: 52세 대표 → 극복 불가가 아니라 판단 불가 + 질문
    a = analysis(_add({**rules["r70"], "evidence": []}))
    c = cond(judge(B_SA, a), "r70")
    assert c.status == "unknown" and c.question is not None


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        (
            "만 19~39세 청년",
            "신규 채용 근로자는 만 19세 이상 39세 이하",
        ),  # 근거에만 있고 문구에 대표자 없음
        ("직원 전원 39세 이하", "직원 전원 39세 이하"),
        ("팀원 전원 만 39세 이하", "팀원 전원 만 39세 이하"),
    ],
)
def test_other_person_wordings_are_downgraded(text, quote):
    rules, _ = _normalized(_age_rule("r71", text, quote))
    assert rules["r71"]["field"] == "custom"


def test_founder_wordings_are_kept():
    """대표자 문구면 근거에 근로자가 함께 나와도 그대로 둔다 (경주 나이·주소 조건)."""
    age = _age_rule("r72", "대표자 만 19~39세", "대표자 및 근로자 모두 19세 이상 39세 이하")
    addr = _rule(
        "r73",
        "대표자 주민등록상 주소지가 경주시",
        "주민등록상 주소지가 경주시",
        field="founder_region",
        op="in",
        value=["경북 경주시"],
    )
    rules, report = _normalized(age, addr)
    assert rules["r72"]["field"] == "founder_age" and rules["r72"]["value"] == [19, 39]
    assert rules["r73"]["field"] == "founder_region"
    assert not any("대표자가 아닌 사람" in d for d in report.downgraded)
