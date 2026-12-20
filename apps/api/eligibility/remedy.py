"""③ 불충족 조건의 보완 (FR-ELG-03·11, TRD 4-5 ③, TC-ELG-04).

remediable = false                        → 극복 불가
remediable = true
  planned_changes에 같은 필드 계획 없음     → 판단 불가 (missing_info, 계획 질문)
  계획 값이 조건을 만족하지 않음            → 극복 불가
  기한이 날짜 & 계획 by ≤ 기한              → 보완 가능
  기한이 날짜 & 계획 by > 기한              → 극복 불가
  기한이 날짜 아님 (협약 전 등) / by 모름   → 보완 가능 + deadline_unclear
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from eligibility.compare import AREA_FIELDS, rule_applies
from eligibility.refdate import _as_date
from schemas.analysis_v1 import Rule
from schemas.eligibility import ConditionRemediation, RemediationPlan
from shared.ksic import normalize_area

Outcome = Literal["remediable", "unmet", "need_plan"]


@dataclass(frozen=True)
class RemedyResult:
    outcome: Outcome
    remediation: ConditionRemediation | None


def plan_key(rule: Rule) -> str:
    """planned_changes[].field: 고정 필드는 그 이름, 정해진 키 custom은 키 이름."""
    return rule.custom_key if rule.field == "custom" and rule.custom_key else rule.field


def find_plan(rule: Rule, company: dict[str, Any]) -> dict[str, Any] | None:
    key = plan_key(rule)
    for plan in company.get("planned_changes") or []:
        if isinstance(plan, dict) and plan.get("field") == key:
            return plan
    return None


def remedy(rule: Rule, company: dict[str, Any], announcement: dict[str, Any]) -> RemedyResult:
    if not rule.remediable or rule.remediation is None:
        return RemedyResult("unmet", None)
    text = rule.remediation.text
    plan = find_plan(rule, company)
    if plan is None:
        return RemedyResult("need_plan", ConditionRemediation(text=text))

    by = _as_date(plan.get("by"))
    info = ConditionRemediation(text=text, plan=RemediationPlan(value=plan.get("value"), by=by))
    satisfied = rule_applies(rule, _plan_value(rule, plan.get("value")))
    if rule.kind == "exclusion":
        satisfied = None if satisfied is None else not satisfied
    if not satisfied:  # False(계획해도 안 맞음) 또는 None(비교 불가)
        return RemedyResult("unmet", info)

    deadline = _deadline(rule, announcement)
    if deadline is None or by is None:
        return RemedyResult("remediable", info.model_copy(update={"deadline_unclear": True}))
    return RemedyResult("remediable" if by <= deadline else "unmet", info)


def _plan_value(rule: Rule, value: Any) -> Any:
    """지역 계획은 '서울' 또는 '경북 경주시'처럼 적는다. 표기가 달라도 표준값으로 맞춘다."""
    if rule.field in AREA_FIELDS and isinstance(value, str):
        return normalize_area(value) or value
    return value


def _deadline(rule: Rule, announcement: dict[str, Any]) -> date | None:
    rem = rule.remediation
    if rem is None:
        return None
    if rem.deadline_type == "date":
        return rem.deadline
    if rem.deadline_type == "before_deadline":
        return _as_date(announcement.get("apply_end"))
    return None  # 협약 전 등: 날짜를 모름
