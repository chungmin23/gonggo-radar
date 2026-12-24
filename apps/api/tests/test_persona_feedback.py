"""페르소나 확인(12/24)에서 나온 분석·판정 오류 (FR-ELG-09·12·13, exp/persona-1224)."""

import pytest

from analysis.verify import VerifyReport, normalize_rules
from eligibility.compare import support_history
from tests.test_analysis_extract import _rule
from tests.test_eligibility_engine import A_SA, B_SA, analysis, cond, judge
from tests.test_eligibility_router import FakeRepo, OpinionLLM, _post, api  # noqa: F401

SME = ["micro", "small", "medium"]


def _r(rid, field, op, value, text="조건", quote="원문 근거", **kw):
    return {**_rule(rid, text, quote), "field": field, "op": op, "value": value, **kw}


def _normalize(*items):
    root = {"op": "AND", "items": list(items)}
    report = VerifyReport()
    normalize_rules(root, report)
    return root, report


def _judge(company, root):
    return judge(company, analysis(lambda raw: raw["eligibility_rules"].update(root=root)))


# ---- 1. 업종 제외가 거꾸로 (공고 121175 스타트업 법률지원) ----


def test_inverted_industry_exclusion_no_longer_rejects_other_industries():
    root, report = _normalize(
        _r(
            "r4",
            "industry",
            "not_in",
            ["G"],
            "도·소매·유통 업종은 지원 불가",
            "단순 카페 운영, 도·소매, 유통 등은 지원 불가",
            kind="exclusion",
        )
    )
    assert (root["items"][0]["op"], root["items"][0]["value"]) == ("in", ["G"])
    assert report.downgraded
    assert _judge(A_SA, root).overall == _judge(B_SA, root).overall == "met"
    assert _judge({**B_SA, "industry_ksic": "G"}, root).overall == "unmet"


@pytest.mark.parametrize(
    "text",
    [
        "제조업이 아닌 기업은 지원 제외",
        "제조업 이외 업종 제외",
        "제조업 외 업종은 신청 불가",
        "제조업을 제외한 업종은 신청 불가",
        "제조업만 신청 가능",
    ],
)
def test_correct_not_in_industry_exclusion_is_kept(text):
    root, _ = _normalize(_r("r1", "industry", "not_in", ["C"], text, kind="exclusion"))
    assert root["items"][0]["op"] == "not_in"


# ---- 2. 모두 맞아야 하는 조건이 OR로 (공고 118943 기술이전 창업지원) ----


def _tech_transfer():
    return _normalize(
        {
            "id": "g1",
            "op": "OR",
            "rules": [
                _r("r2", "region", "in", ["경기"], "경기도 내 창업기업"),
                _r("r3", "business_age_years", "lte", 7, "창업 7년 이내 기업", unit="year"),
                _r("r4", "company_size", "in", SME, "중소기업"),
                _r("r5", "is_pre_founder", "eq", True, "사업자등록이 없는 창업예정자"),
                _r("r6", "custom", None, None, "사업자등록을 경기도 내에 새로 하여야 함"),
            ],
        }
    )


def test_flattened_company_branch_requires_every_condition():
    root, report = _tech_transfer()
    ids = [r["id"] for i in root["items"] for r in i.get("rules", [i])]
    assert len(ids) == len(set(ids))
    assert [i["id"] for i in root["items"]] == ["g1", "g1_2", "g1_3", "r6"]
    assert any("모두 갖춰야" in d for d in report.downgraded)

    b = {**B_SA, "company_size": "small"}
    assert _judge(b, root).overall == "unmet"  # 서울, 9년 차: 예전엔 '중소기업' 하나로 통과
    assert [g.status for g in _judge(A_SA, root).groups] == ["met"] * 3  # 예비창업자
    young = {**b, "region": "경기", "founded_at": "2024-01-01"}
    assert [g.status for g in _judge(young, root).groups] == ["met"] * 3
    assert _judge({**young, "region": "서울"}, root).overall == "unmet"


def test_pre_founder_or_region_only_is_left_alone():
    root, _ = _normalize(
        {
            "id": "g1",
            "op": "OR",
            "rules": [
                _r("r1", "is_pre_founder", "eq", True, "예비창업자"),
                _r("r2", "region", "in", ["서울"], "서울 소재 기업"),
            ],
        }
    )
    assert len(root["items"]) == 1 and len(root["items"][0]["rules"]) == 2


# ---- 3. 팀 신청 조건이 개인 신청자에게도 (공고 128437 경주) ----


@pytest.mark.parametrize(
    "text",
    [
        "팀 신청은 팀원 50% 이상이 청년으로 구성",
        "팀이면 팀원 50% 이상 청년",
        "팀 신청 시 팀원 50% 이상 청년",
        "컨소시엄인 경우 주관기관이 중소기업",
    ],
)
def test_team_only_condition_is_not_asked_and_never_rejects(text):
    root, _ = _normalize(_r("r3", "custom", None, None, text))
    no = {**A_SA, "answers": {"128244": {"r3": {"answer": False}}}}
    c = cond(_judge(no, root), "r3")
    assert (c.status, c.reason, c.question) == ("unknown", "qualitative", None)


@pytest.mark.parametrize("text", ["팀장이 청년이어야 함", "팀원 5명 이상", "시제품 보유"])
def test_other_custom_conditions_are_still_asked(text):
    root, _ = _normalize(_r("r3", "custom", None, None, text))
    assert root["items"][0]["qualitative"] is False


# ---- 4. "국내 제조기업"에서 갈라진 "국내 기업" (공고 128085 스마트공장) ----


def test_redundant_domestic_condition_is_dropped_only_when_same_sentence():
    quote = "국내 제조기업 중 중소기업"
    domestic = _r("r3", "custom", None, None, "국내 기업", quote, qualitative=True)
    root, report = _normalize(_r("r1", "industry", "in", ["C"], "제조업", quote), domestic)
    assert [i["id"] for i in root["items"]] == ["r1"] and report.downgraded

    alone, _ = _normalize(
        _r("r1", "industry", "in", ["C"], "제조업", "제조업 영위 기업"),
        _r("r3", "custom", None, None, "국내 기업", quote, qualitative=True),
    )
    assert [i["id"] for i in alone["items"]] == ["r1", "r3"]


# ---- 5. 다시 분석하면 같은 번호의 다른 조건에 예전 의견 ----


def test_opinion_not_reused_when_same_rule_id_is_another_condition(api):  # noqa: F811
    repo, llm = FakeRepo(), OpinionLLM()
    client = api(repo, llm)
    _post(client)
    _post(client)
    assert llm.calls == 1

    changed = repo.analyses[1].model_copy(deep=True)  # 공고(analyzed_hash)는 그대로
    for item in changed.eligibility_rules.root.items:
        for r in getattr(item, "rules", [item]):
            if r.id == "r5":
                r.text = "지원 제외 업종"
    repo.analyses[1] = changed
    _post(client)
    assert llm.calls == 2

    for row in repo.saved.values():  # 지문이 없는 예전 저장분도 다시 만든다
        row["opinion"].pop("rule_key")
    _post(client)
    assert llm.calls == 3


# ---- 6. 이전 지원 칸에 무엇을 써도 충족 ----


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("", None),
        ("없음", []),
        (" 해당 없음. ", []),
        ("아니요", []),
        (False, []),
        ([], []),
        (["없음"], []),
        ("2025 예비창업패키지, 스마트공장", ["2025 예비창업패키지", "스마트공장"]),
        ("없음에 가까움", ["없음에 가까움"]),  # 뜻이 분명하지 않으면 사람 확인으로
    ],
)
def test_support_history(value, expected):
    assert support_history(value) == expected


@pytest.mark.parametrize(
    ("value", "status", "reason"),
    [
        ("없음", "met", None),
        ([], "met", None),
        ("같은 사업계획서로 2026년 스마트공장 지원을 받고 있음", "unknown", "ambiguous"),
        (["2025 예비창업패키지"], "unknown", "ambiguous"),
        (None, "unknown", "missing_info"),
    ],
)
def test_prior_support_exclusion(value, status, reason):
    rule = _r(
        "r12",
        "custom",
        "eq",
        True,
        "동일·유사한 사업계획서로 정부 지원을 받은 경우",
        kind="exclusion",
        custom_key="prior_support",
    )
    root, _ = _normalize(rule)
    c = cond(_judge({**B_SA, "extra_fields": {"prior_support": value}}, root), "r12")
    assert (c.status, c.reason) == (status, reason)
