"""자격 판정 엔진 (FR-ELG-01~06·08~12·14·15, TRD 4-5 ①②③⑤).

순수 함수: 분석 결과 + 공고 날짜 + 기업 값 → 판정. DB·LLM을 쓰지 않으므로 같은 입력이면
항상 같은 결과가 나온다 (NFR-ELG-02). 정성 조건 의견(④)은 service.py가 결과에 덧붙인다.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from eligibility.aggregate import best, preferences, template_variant, worst
from eligibility.compare import AREA_FIELDS, company_value, rule_applies
from eligibility.refdate import LABELS, reference_date
from eligibility.remedy import plan_key, remedy
from schemas.analysis_v1 import AnnouncementAnalysisRow, Rule, RuleGroup
from schemas.eligibility import (
    Condition,
    EligibilityResponse,
    EligibilityStatus,
    GroupResult,
    Question,
    QuestionItem,
    ReferenceDateOut,
)
from shared.ksic import (
    BUSINESS_STATUS,
    COMPANY_SIZES,
    EXTRA_FIELDS,
    KSIC_SECTIONS,
    REGIONS,
)
from shared.sigungu import SIGUNGU

# 고정 필드 → (company_profiles 컬럼, 질문, 입력 형식, 선택지)
_COLUMN_QUESTIONS: dict[str, tuple[str, str, str, list[str] | None]] = {
    "business_age_years": ("founded_at", "개업일(사업 개시일)은 언제인가요?", "date", None),
    "founder_age": ("founder_birth", "대표자 생년월일은 언제인가요?", "date", None),
    "region": ("region", "사업장 소재지(시도)는 어디인가요?", "select", list(REGIONS)),
    "annual_revenue": ("annual_revenue", "최근 연매출은 얼마인가요? (원)", "number", None),
    "employee_count": ("employee_count", "상시 근로자 수는 몇 명인가요?", "number", None),
    "industry": (
        "industry_ksic",
        "주 업종(한국표준산업분류 대분류)은 무엇인가요?",
        "select",
        list(KSIC_SECTIONS),
    ),
    "business_status": (
        "business_status",
        "영업 상태는 어떤가요?",
        "select",
        list(BUSINESS_STATUS),
    ),
    "is_pre_founder": ("is_pre_founder", "예비창업자(사업자 등록 전)인가요?", "boolean", None),
    "company_size": (
        "company_size",
        "기업 규모는 어떻게 되나요? (해당하는 가장 작은 범주)",
        "select",
        list(COMPANY_SIZES),
    ),
    "founder_region": (
        "founder_region",
        "대표자 주민등록상 주소(시도)는 어디인가요?",
        "select",
        list(REGIONS),
    ),
}
_SIGUNGU_QUESTIONS = {
    "region": ("region_sigungu", "사업장 소재지 시군구는 어디인가요?"),
    "founder_region": ("founder_sigungu", "대표자 주민등록상 주소 시군구는 어디인가요?"),
}
_EXTRA_INPUT = {
    "boolean": "boolean",
    "select": "select",
    "multi": "select",
    "number": "number",
    "tags": "text",
}


def question_for(rule: Rule, company: dict[str, Any] | None = None) -> Question:
    """정보가 없을 때 무엇을 어디에 물을지 (FR-ELG-06, TRD 4-5 추가 질문 표).

    지역은 시도를 알고 시군구만 모를 때 그 시도의 시군구 목록으로 묻는다.
    """
    if rule.field in AREA_FIELDS:
        sido = (company or {}).get(AREA_FIELDS[rule.field][0])
        if sido and SIGUNGU.get(sido):
            col, label = _SIGUNGU_QUESTIONS[rule.field]
            return Question(
                target="column", key=col, label=label, input="select", options=list(SIGUNGU[sido])
            )
    if rule.field in _COLUMN_QUESTIONS:
        col, label, kind, options = _COLUMN_QUESTIONS[rule.field]
        return Question(target="column", key=col, label=label, input=kind, options=options)  # type: ignore[arg-type]
    if rule.custom_key:
        spec = EXTRA_FIELDS[rule.custom_key]
        return Question(
            target="extra_fields",
            key=rule.custom_key,
            label=spec["question"],
            input=_EXTRA_INPUT[spec["type"]],  # type: ignore[arg-type]
            options=spec.get("options"),
        )
    return Question(
        target="answers", key=rule.id, label=f"'{rule.text}'에 해당하나요?", input="boolean"
    )


def plan_question(rule: Rule) -> Question:
    text = rule.remediation.text if rule.remediation else rule.text
    return Question(
        target="planned_changes",
        key=plan_key(rule),
        label=f"보완 계획이 있나요? ({text}) — 바꿀 값과 날짜",
        input="text",
    )


def _answer(company: dict[str, Any], announcement_id: int, rule_id: str) -> Any:
    answers = (company.get("answers") or {}).get(str(announcement_id)) or {}
    item = answers.get(rule_id)
    return item.get("answer") if isinstance(item, dict) else item


# "기창업자는 …", "기존 사업자가 …", "기창업자의 경우 …"처럼 기창업자만 대상인 조건 (E2E 12/20 N11).
# "기창업자만"·"기창업자에 한해"는 예비창업자를 막는 조건이라 넣지 않는다.
_EXISTING_SUBJECT = (
    r"(?:기\s*창업\s*(?:자|기업|팀)|기존\s*(?:창업자|사업자)|기\s*사업자)\s*"
    r"(?:는|은|가|이|의\s*경우|인\s*경우|일\s*경우)(?![가-힣])"
)
_EXISTING_ONLY_RE = re.compile(r"^\s*[\[(<]?\s*" + _EXISTING_SUBJECT)
# 공고문 인용은 글머리(○ ※ - ① 1. 가.)로 시작할 수 있다
_QUOTE_LEAD = r"^[\s\-–·•※○●◦▪*\[(<]*(?:[①-⑳]|\d{1,2}[.)]|[가-하][.)])?\s*"
_EXISTING_QUOTE_RE = re.compile(_QUOTE_LEAD + _EXISTING_SUBJECT)
NOT_TARGET_VALUE = "예비창업자 (기창업자 대상 조건 아님)"
PRE_FOUNDER_SIZE_VALUE = "예비창업자 (기업 규모 해당 없음)"


def targets_existing_business(rule: Rule) -> bool:
    """조건이 기창업자만 대상으로 하는지. 예비창업자에게는 해당 없음 (N11).

    LLM이 조건 문구에서 대상을 빼는 일이 있어(N11-b: "기창업자가 동종 사업을 이전해 신청" →
    "동종 사업을 이전해 신청하는 경우 제외") 근거 원문이 대상으로 시작해도 같다고 본다.
    인용에 예비창업자가 함께 나오면 대상이 섞인 것이라 보지 않는다.
    """
    if _EXISTING_ONLY_RE.match(rule.text or ""):
        return True
    quotes = [e.quote for e in rule.evidence]
    if any("예비" in q for q in quotes):
        return False
    return any(_EXISTING_QUOTE_RE.match(q) for q in quotes)


def evaluate_rule(
    rule: Rule,
    company: dict[str, Any],
    announcement: dict[str, Any],
    on: date,
    group: str | None,
) -> Condition:
    base = {
        "rule_id": rule.id,
        "group": group,
        "kind": rule.kind,
        "text": rule.text,
        "field": rule.field,
        "custom_key": rule.custom_key,
        "evidence": rule.evidence,
    }
    if company.get("is_pre_founder") is True and targets_existing_business(rule):
        # 기창업자 대상 조건은 예비창업자에게 해당 없음 → 충족. 질문·정성 의견도 만들지 않는다 (N11)
        return Condition(**base, company_value=NOT_TARGET_VALUE, status="met")
    if (
        rule.field == "company_size"
        and company.get("is_pre_founder") is True
        and company.get("company_size") is None
    ):
        return _pre_founder_size(rule, base)
    if rule.field == "custom" and not rule.custom_key:
        if rule.qualitative:  # 정성 조건: 코드로 판단하지 않는다 (FR-ELG-07)
            return Condition(**base, status="unknown", reason="qualitative")
        answer = _answer(company, announcement["id"], rule.id)  # 자기 신고 (이 공고에만)
        if not isinstance(answer, bool):
            return Condition(
                **base, status="unknown", reason="missing_info", question=question_for(rule)
            )
        applies: bool | None = answer
        value: Any = answer
    elif rule.field == "industry" and not _ksic_list(rule.value):
        return Condition(**base, status="unknown", reason="ambiguous")  # TC-ELG-05
    else:
        value = company_value(rule, company, on)
        if rule.custom_key == "prior_support" and value:
            # 받은 적은 있지만 이 조건이 말하는 사업·계획서인지는 이름만으로 모른다 → 사람 확인
            return Condition(**base, company_value=value, status="unknown", reason="ambiguous")
        applies = rule_applies(rule, value)
        if applies is None:  # 모르면 판단 불가 + 질문 (NFR-ELG-03)
            return Condition(
                **base,
                company_value=value,
                status="unknown",
                reason="missing_info",
                question=question_for(rule, company),
            )

    ok = applies if rule.kind == "eligibility" else not applies  # 제외 조건은 해당하면 불충족
    display = round(value, 1) if isinstance(value, float) else value
    if ok:
        return Condition(**base, company_value=display, status="met")
    result = remedy(rule, company, announcement)
    if result.outcome == "need_plan":
        return Condition(
            **base,
            company_value=display,
            status="unknown",
            reason="missing_info",
            remediation=result.remediation,
            question=plan_question(rule),
        )
    return Condition(
        **base, company_value=display, status=result.outcome, remediation=result.remediation
    )


def _pre_founder_size(rule: Rule, base: dict[str, Any]) -> Condition:
    """예비창업자 + 기업 규모 비움('해당 없음'): 아직 기업이 없어 규모가 없다 (E2E N7).

    - "대기업 제외"처럼 특정 규모를 막는 제외 조건(in·eq) → 해당하지 않으므로 충족
    - 자격 조건("중소기업만")과 "중소기업이 아니면 제외"(not_in·neq) → 예비창업자도 되는지는
      공고마다 달라 코드가 정하지 않는다. 판단 불가(사람 확인)로 두고, 규모를 다시 묻지 않는다.
    """
    if rule.kind == "exclusion" and rule.op in ("in", "eq"):
        return Condition(**base, company_value=PRE_FOUNDER_SIZE_VALUE, status="met")
    return Condition(
        **base, company_value=PRE_FOUNDER_SIZE_VALUE, status="unknown", reason="ambiguous"
    )


def _ksic_list(value: Any) -> bool:
    values = value if isinstance(value, list) else [value]
    return bool(values) and all(isinstance(v, str) and v in KSIC_SECTIONS for v in values)


def evaluate(
    analysis: AnnouncementAnalysisRow,
    announcement: dict[str, Any],
    company: dict[str, Any],
    *,
    company_id: int | None,
    today: date | None = None,
    stale: bool = False,
) -> EligibilityResponse:
    rules = analysis.eligibility_rules
    on, source = reference_date(rules.reference_date, announcement, today)

    conditions: list[Condition] = []
    groups: list[GroupResult] = []
    item_statuses: list[EligibilityStatus] = []
    for item in rules.root.items if rules.root else []:
        if isinstance(item, RuleGroup):
            gid = item.id or f"g{len(groups) + 1}"
            conds = [evaluate_rule(r, company, announcement, on, gid) for r in item.rules]
            conditions.extend(conds)
            statuses = [c.status for c in conds]
            status = best(statuses) if item.op == "OR" else worst(statuses)
            groups.append(
                GroupResult(id=gid, op=item.op, rule_ids=[r.id for r in item.rules], status=status)
            )
            item_statuses.append(status)
        else:
            cond = evaluate_rule(item, company, announcement, on, None)
            conditions.append(cond)
            item_statuses.append(cond.status)
    if rules.root and rules.root.op == "OR":
        overall = best(item_statuses)
    else:
        overall = worst(item_statuses)
    if not item_statuses:  # 자격 조건을 찾지 못함 → 조건 없음이 아니라 판단 불가 (FR-ANA-09)
        overall = "unknown"

    # 같은 저장 위치를 묻는 질문은 한 번만 (OR 묶음이 이미 충족이면 그 안의 질문은 뺀다)
    satisfied_groups = {g.id for g in groups if g.op == "OR" and g.status == "met"}
    questions: list[QuestionItem] = []
    seen: set[tuple[str, str]] = set()
    for c in conditions:
        if c.question is None or c.group in satisfied_groups:
            continue
        key = (c.question.target, c.question.key)
        if key in seen:
            continue
        seen.add(key)
        questions.append(QuestionItem(rule_id=c.rule_id, **c.question.model_dump()))

    prefs = (
        analysis.preferences.value if analysis.preferences and analysis.preferences.value else []
    )
    return EligibilityResponse(
        announcement_id=analysis.announcement_id,
        company_id=company_id,
        reference_date=ReferenceDateOut(value=on, source=source, label=LABELS[source]),
        overall=overall,
        conditions=conditions,
        groups=groups,
        questions=questions,
        preferences=preferences(prefs, company),
        template_variant=template_variant(analysis.template_sections.variants, company),
        stale_analysis=stale,
        warnings=[],
    )
