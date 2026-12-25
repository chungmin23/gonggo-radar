"""섹션 필수 조건 검증 (FR-PLN-04, FR-PLN-18, DATA_MODEL 6-11 code_checks).

LLM 없이 코드로만 판단한다. 필수 검사가 하나라도 실패하면 개선 대상이다 (TRD 4-6 decide).
참고 검사(ADVISORY_CHECKS)는 결과를 보여 주고 개선 프롬프트에 넘기기만 하고,
미달 판정에는 쓰지 않는다. 정량 지표는 허용 사실이 없으면 쓸 수 없으므로,
이것으로 개선을 돌리면 숫자를 지어내게 밀어붙이게 된다.
"""

from __future__ import annotations

import re

from plans.facts import AllowedFacts, extract_numbers, find_unknown_numbers
from schemas.analysis_v1 import TemplateSection
from schemas.plans import CodeCheck

ADVISORY_CHECKS = frozenset({"style_structure", "kpi"})

# 사업비는 표 행(| 항목 | 금액 |)으로 쓰게 한다 (생성 프롬프트).
# 표가 없을 때만 목록(- 항목: 금액)을 본다.
# 본문이 개조식이면 '- 월 20,000원 구독' 같은 일반 문장도 목록 줄이라, 표가 있으면 표만 더한다.
_BUDGET_TABLE_ROW_RE = re.compile(r"^\s*\|")
_BUDGET_LIST_ROW_RE = re.compile(r"^\s*[-*·•]")
_BUDGET_TOTAL_RE = re.compile(r"합\s*계|총\s*액|총\s*사업비|^\s*\|?\s*계\s*\|")
# 개조식 줄: 글머리표·번호·표 행으로 시작
_LIST_LINE_RE = re.compile(r"^\s*(?:[-*·•▪◦○●□■|]|\d+[.)]|\(\d+\)|[가-하][.)])")
# 이보다 긴 줄글 한 줄(문단)은 심사위원이 핵심을 찾기 어렵다
PROSE_LINE_MAX = 300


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
    if text.strip():
        long_prose = [
            line
            for line in text.splitlines()
            if len(line.strip()) > PROSE_LINE_MAX and not _LIST_LINE_RE.match(line)
        ]
        checks.append(
            CodeCheck(
                check="style_structure",
                ok=not long_prose,
                value=len(long_prose),
                limit=PROSE_LINE_MAX,
            )
        )
        # 측정 가능한 지표 = 단위가 붙은 금액·비율·수량.
        # 연도·기간(2027년, 6개월)은 extract_numbers가 뺀다
        metrics = [n for n in extract_numbers(text) if n.unit != "none"]
        checks.append(CodeCheck(check="kpi", ok=bool(metrics), value=len(metrics)))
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
    lines = text.splitlines()
    row_re = (
        _BUDGET_TABLE_ROW_RE
        if any(_BUDGET_TABLE_ROW_RE.match(line) for line in lines)
        else _BUDGET_LIST_ROW_RE
    )
    total = 0
    for line in lines:
        if not row_re.match(line) or _BUDGET_TOTAL_RE.search(line):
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
