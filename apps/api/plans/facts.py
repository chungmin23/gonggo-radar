"""허용 사실 집합과 숫자 추출·단위 정규화 (FR-PLN-18, TRD 4-6 load·code_check).

허용 사실 = 기업 정보 + plan_info + 공고 전용 입력 + 공고 기본 정보 (TRD 1-3).
생성 프롬프트에는 이 사실만 넣고, 계획서 본문의 숫자는 이 집합과 값으로 비교한다.
본문의 %는 사실 속 %와만 비교한다 (다른 단위의 같은 값은 근거가 아님).

예외 (숫자로 보지 않음, D8에 Eval 결과로 조정):
- 연도 (1900~2099, 단위 없음 또는 '년')
- 줄 앞 목록 번호 (1. / 2) / (3))
- 시간·순서 단위 (년, 개월, 월, 일, 주, 분기, 차, 단계, 시간)
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from schemas.plans import NeedsInfo, NeedsInfoOut, PlanInfo, UnknownNumber

Unit = Literal["won", "percent", "count", "none"]

_BIG = {"조": Decimal(10) ** 12, "억": Decimal(10) ** 8, "만": Decimal(10) ** 4}
_SMALL = {"천": Decimal(1000), "백": Decimal(100)}
_TIME_UNITS = ("개월", "분기", "단계", "시간", "년", "월", "일", "주", "차")
_COUNT_UNITS = ("명", "개", "건", "배", "곳", "회", "종", "위", "대", "社")

_NUM = r"\d[\d,]*(?:\.\d+)?"
# 숫자 1묶음: 1,200 / 2천 / 3.5억 / 2천만
_GROUP = rf"(?P<n>{_NUM})\s*(?P<small>[천백])?\s*(?P<big>[조억만])?"
_GROUP_RE = re.compile(_GROUP)
_TOKEN_RE = re.compile(
    rf"(?<![A-Za-z0-9.\-/])(?P<amount>{_GROUP}(?:\s*{_NUM}\s*[천백]?\s*[조억만])*)"
    rf"\s*(?P<unit>원|%|퍼센트|{'|'.join(_TIME_UNITS + _COUNT_UNITS)})?"
)
_LIST_MARKER_RE = re.compile(r"^(\s*)(?:\(\d+\)|\d+[.)])(?=\s)", re.MULTILINE)


@dataclass(frozen=True)
class FoundNumber:
    text: str
    value: Decimal
    unit: Unit

    @property
    def normalized(self) -> str:
        v = format(self.value.normalize(), "f")
        return {"won": f"{v}원", "percent": f"{v}%"}.get(self.unit, v)


@dataclass
class AllowedFacts:
    """허용 사실. data는 생성 프롬프트용 원본, number_values·percent_values·names는 검사용."""

    data: dict[str, Any] = field(default_factory=dict)
    number_values: set[Decimal] = field(default_factory=set)
    percent_values: set[Decimal] = field(default_factory=set)  # 본문의 %는 이 값과만 맞춘다
    names: set[str] = field(default_factory=set)


def _amount_value(amount: str) -> tuple[Decimal, bool]:
    """'1억 2천만' → (120000000, 큰 단위 있음)."""
    total = Decimal(0)
    has_big = False
    for m in _GROUP_RE.finditer(amount):
        v = Decimal(m["n"].replace(",", ""))
        if m["small"]:
            v *= _SMALL[m["small"]]
        if m["big"]:
            v *= _BIG[m["big"]]
            has_big = True
        total += v
    return total, has_big


def extract_numbers(text: str) -> list[FoundNumber]:
    text = _LIST_MARKER_RE.sub(lambda m: m[1] + " ", text)
    found: list[FoundNumber] = []
    for m in _TOKEN_RE.finditer(text):
        unit_text = m["unit"]
        if unit_text in _TIME_UNITS:
            continue
        value, has_big = _amount_value(m["amount"])
        if unit_text in (None, "년") and not has_big and _is_year(m["amount"]):
            continue
        if unit_text == "원" or has_big:
            unit: Unit = "won"
        elif unit_text in ("%", "퍼센트"):
            unit = "percent"
        elif unit_text:
            unit = "count"
        else:
            unit = "none"
        found.append(FoundNumber(text=m[0].strip(), value=value, unit=unit))
    return found


def _is_year(amount: str) -> bool:
    return bool(re.fullmatch(r"(19|20)\d\d", amount.strip()))


def build_facts(
    *,
    company: Mapping[str, Any],
    plan_info: Mapping[str, Any],
    inputs: Mapping[str, Any] | None = None,
    announcement: Mapping[str, Any] | None = None,
) -> AllowedFacts:
    data = {
        "company": dict(company),
        "plan_info": dict(plan_info),
        "inputs": dict(inputs or {}),
        "announcement": dict(announcement or {}),
    }
    values: set[Decimal] = set()
    percents: set[Decimal] = set()
    for v in _leaves(data):
        if isinstance(v, bool):
            continue
        if isinstance(v, int | float):
            values.add(Decimal(str(v)))
        elif isinstance(v, str):
            for n in extract_numbers(v):
                values.add(n.value)
                if n.unit == "percent":
                    percents.add(n.value)
    names = {n for n in (company.get("name"), plan_info.get("founder_name")) if n}
    return AllowedFacts(data=data, number_values=values, percent_values=percents, names=names)


def _leaves(obj: Any) -> Iterable[Any]:
    if isinstance(obj, Mapping):
        for v in obj.values():
            yield from _leaves(v)
    elif isinstance(obj, list | tuple):
        for v in obj:
            yield from _leaves(v)
    else:
        yield obj


def find_unknown_numbers(text: str, facts: AllowedFacts) -> list[UnknownNumber]:
    """%는 % 사실과만 맞춘다 (직원 50명이 '점유율 50%'의 근거가 되지 않게)."""
    return [
        UnknownNumber(text=n.text, normalized=n.normalized)
        for n in extract_numbers(text)
        if n.value not in (facts.percent_values if n.unit == "percent" else facts.number_values)
    ]


def to_needs_info(section_key: str, items: Iterable[NeedsInfoOut]) -> list[NeedsInfo]:
    """LLM이 낸 추가 정보 요청 → needs_info (6-10).

    plan_info 표준 키면 profile, 아니면 이 공고 전용(plan).
    """
    seen: set[str] = set()
    result: list[NeedsInfo] = []
    for n in items:
        if n.key in seen:
            continue
        seen.add(n.key)
        scope = "profile" if n.key in PlanInfo.model_fields else "plan"
        result.append(
            NeedsInfo(
                section_key=section_key, key=n.key, label=n.label, reason=n.reason, scope=scope
            )
        )
    return result
