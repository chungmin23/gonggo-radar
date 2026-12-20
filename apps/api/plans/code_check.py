"""섹션 필수 조건 검증 (FR-PLN-04, FR-PLN-18, DATA_MODEL 6-11 code_checks).

LLM 없이 코드로만 판단한다. 실패한 검사가 하나라도 있으면 개선 대상이다 (TRD 4-6 decide).
"""

from __future__ import annotations

import re

from plans.facts import AllowedFacts, extract_numbers, find_unknown_numbers
from schemas.analysis_v1 import TemplateSection
from schemas.plans import CodeCheck

# 사업비는 표 행(| 항목 | 금액 |) 또는 목록(- 항목: 금액)으로 쓰게 한다 (생성 프롬프트).
_BUDGET_ROW_RE = re.compile(r"^\s*(?:\||[-*·•])")
_BUDGET_TOTAL_RE = re.compile(r"합\s*계|총\s*액|총\s*사업비|^\s*\|?\s*계\s*\|")


def run_code_checks(section: TemplateSection, text: str, facts: AllowedFacts) -> list[CodeCheck]:
    checks = [CodeCheck(check="missing", ok=bool(text.strip()))]
    if section.max_chars is not None:
        n = len(text)
        checks.append(
            CodeCheck(check="length", ok=n <= section.max_chars, value=n, limit=section.max_chars)
        )
    if section.budget is not None:
        budget = _budget_check(text, _lookup(facts, section.budget.total_key))
        if budget is not None:
            checks.append(budget)
    if section.blind:
        exposed = sorted(name for name in facts.names if name in text)
        checks.append(CodeCheck(check="blind", ok=not exposed, found=exposed))
    unknown = find_unknown_numbers(text, facts)
    checks.append(CodeCheck(check="unknown_number", ok=not unknown, numbers=unknown))
    return checks


def _lookup(facts: AllowedFacts, key: str) -> int | None:
    for source in ("inputs", "plan_info"):
        value = facts.data.get(source, {}).get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.replace(",", "").strip().isdigit():
            return int(value.replace(",", ""))  # 예전에 글자로 저장된 총액
    return None


def _budget_check(text: str, expected: int | None) -> CodeCheck | None:
    """항목 행의 첫 금액을 더해 총액과 비교. 총액을 모르면 검사하지 않는다 (준비 단계에서 막힘)."""
    if expected is None:
        return None
    total = 0
    for line in text.splitlines():
        if not _BUDGET_ROW_RE.match(line) or _BUDGET_TOTAL_RE.search(line):
            continue
        numbers = extract_numbers(line)
        # '금액(원)' 머리글 표는 칸에 '원'을 안 붙이는 일이 많다.
        # 원 단위가 없으면 1,000 이상 맨숫자를 금액으로 본다 (앞쪽 순번 칸 1·2는 제외)
        amounts = [n for n in numbers if n.unit == "won"] or [
            n for n in numbers if n.unit == "none" and n.value >= 1000
        ]
        if amounts:
            total += int(amounts[0].value)
    return CodeCheck(check="budget_sum", ok=total == expected, value=total, expected=expected)
