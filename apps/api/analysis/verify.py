"""⑤ 근거 검증과 자격 조건 정규화 (FR-ANA-08·09, FR-ELG-09, NFR-ANA-02·05, TC-ANA-05·10).

- 근거 quote가 그 파일의 parsed_text에 실제로 있는지 본다 (공백·표 기호를 빼고 비교).
  찾으면 line을 실제 위치로 바로잡고, PDF는 line 대신 page를 채운다.
- 근거가 하나도 남지 않은 값은 버린다 (조건은 그 조건만, 칸 전체면 status = not_found).
- 자격 조건이 허용 필드·연산자·단위·표준값에 맞지 않으면 field = custom으로 내린다
  (원문 text는 보존).
"""

from __future__ import annotations

import bisect
import copy
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from analysis.parsers.pdf import PAGE_MARK
from analysis.segment import FileDoc
from shared.ksic import (
    BUSINESS_STATUS,
    COMPANY_SIZES,
    EXTRA_FIELDS,
    KSIC_SECTIONS,
    NATIONWIDE,
    REGIONS,
    normalize_area,
)

_DROP = re.compile(r"[\s|¦]+")
_UNIFY = str.maketrans(
    {
        **dict.fromkeys("ㆍ‧•∙", "·"),
        **dict.fromkeys("‘’", "'"),
        **dict.fromkeys("“”", '"'),
        **dict.fromkeys("∼～〜", "~"),
        **dict.fromkeys("－–—", "-"),
    }
)
MIN_QUOTE_CHARS = 4


def _norm(text: str) -> str:
    return _DROP.sub("", text.translate(_UNIFY))


@dataclass
class _FileIndex:
    text: str
    line_starts: list[int]  # 정규화 글자 위치 → 줄 (bisect)
    pages: list[int | None]  # 줄(0부터) → 페이지
    is_pdf: bool


class TextIndex:
    def __init__(self, docs: list[FileDoc]):
        self.files: dict[int, _FileIndex] = {}
        for d in docs:
            parts, starts, pages = [], [], []
            pos = 0
            page = None
            is_pdf = False
            for line in d.lines:
                m = PAGE_MARK.match(line)
                if m:
                    page = int(m.group(1))
                    is_pdf = True
                n = "" if m else _norm(line)
                starts.append(pos)
                pages.append(page)
                parts.append(n)
                pos += len(n)
            self.files[d.file_id] = _FileIndex("".join(parts), starts, pages, is_pdf)

    def locate(
        self, file_id: int, quote: str, hint_line: int | None
    ) -> tuple[int, int | None] | None:
        """(줄 번호 1부터, 페이지) 또는 못 찾으면 None."""
        f = self.files.get(file_id)
        q = _norm(quote or "")
        if f is None or len(q) < MIN_QUOTE_CHARS:
            return None
        hits = [m.start() for m in re.finditer(re.escape(q), f.text)]
        if not hits:
            return None
        lines = [bisect.bisect_right(f.line_starts, h) for h in hits]  # 1부터
        best = min(lines, key=lambda ln: abs(ln - hint_line) if hint_line else 0)
        return best, f.pages[best - 1]


@dataclass
class VerifyReport:
    invalid: list[str] = field(default_factory=list)  # 다시 추출할 때 알려 줄 근거
    dropped: list[str] = field(default_factory=list)  # 버린 값 설명
    downgraded: list[str] = field(default_factory=list)  # custom으로 내린 조건


def _check_evidence(
    evs: list[dict[str, Any]] | None, index: TextIndex, allowed: set[int], report: VerifyReport
) -> list[dict[str, Any]]:
    valid = []
    for ev in evs or []:
        fid = ev.get("file_id")
        hit = index.locate(fid, ev.get("quote", ""), ev.get("line")) if fid in allowed else None
        if hit is None:
            report.invalid.append(f'- [{fid}:{ev.get("line")}] "{(ev.get("quote") or "")[:80]}"')
            continue
        line, page = hit
        if index.files[fid].is_pdf:
            valid.append({**ev, "line": None, "page": page})
        else:
            valid.append({**ev, "line": line, "page": None})
    return valid


def _field_value(fv: dict[str, Any] | None, index, allowed, report, name: str) -> dict | None:
    if fv is None:
        return None
    fv["evidence"] = _check_evidence(fv.get("evidence"), index, allowed, report)
    if fv.get("status") == "found" and not fv["evidence"]:
        report.dropped.append(f"{name}: 근거 확인 실패")
        fv.update(status="not_found", value=None)
    return fv


# ---- 그룹별 ----


def verify_basic(out: dict, index: TextIndex, allowed: set[int], report: VerifyReport) -> dict:
    out["basic"] = _field_value(out["basic"], index, allowed, report, "기본 정보")
    return out


def verify_evaluation(out: dict, index, allowed, report) -> dict:
    out["evaluation_criteria"] = _field_value(
        out["evaluation_criteria"], index, allowed, report, "평가 기준"
    )
    return out


def verify_documents(out: dict, index, allowed, report) -> dict:
    out["required_documents"] = _field_value(
        out["required_documents"], index, allowed, report, "제출서류"
    )
    return out


def verify_template(out: dict, index, allowed, report) -> dict:
    ts = out["template_sections"]
    variants = []
    for v in ts.get("variants") or []:
        sections = []
        for s in v.get("sections") or []:
            s["evidence"] = _check_evidence(s.get("evidence"), index, allowed, report)
            if s["evidence"]:
                sections.append(s)
            else:
                report.dropped.append(f"양식 섹션 '{s.get('title')}': 근거 확인 실패")
        if sections:
            for i, s in enumerate(sections, start=1):
                s["key"] = f"s{i}"
            variants.append({**v, "sections": sections})
    ts["variants"] = variants
    if ts.get("status") == "found" and not variants:
        ts["status"] = "not_found"
    return out


def verify_eligibility(out: dict, index, allowed, report) -> dict:
    er = out["eligibility_rules"]
    ref = er.get("reference_date")
    if ref and ref.get("type") != "not_found":
        ref["evidence"] = _check_evidence(ref.get("evidence"), index, allowed, report)
        if not ref["evidence"]:
            report.dropped.append("판단 기준일: 근거 확인 실패")
            er["reference_date"] = {"type": "not_found", "value": None, "evidence": []}

    root = er.get("root")
    if root:
        items = []
        for item in root.get("items") or []:
            if "rules" in item:  # 그룹
                rules = [r for r in item["rules"] if _keep_rule(r, index, allowed, report)]
                if rules:
                    items.append({**item, "rules": rules})
            elif _keep_rule(item, index, allowed, report):
                items.append(item)
        root["items"] = items
        if not items:
            er["root"] = None
    if er.get("status") == "found" and not er.get("root"):
        er["status"] = "not_found"
    if er.get("root"):
        ref_type = (er.get("reference_date") or {}).get("type")
        normalize_rules(er["root"], report, agreement_ref=ref_type == "agreement_date")

    prefs = out.get("preferences")
    if prefs:
        kept = []
        for p in prefs.get("value") or []:
            p["evidence"] = _check_evidence(p.get("evidence"), index, allowed, report)
            if p["evidence"]:
                kept.append(p)
            else:
                report.dropped.append(f"우대 '{p.get('text')}': 근거 확인 실패")
        prefs["value"] = kept or None
        prefs["evidence"] = _check_evidence(prefs.get("evidence"), index, allowed, report)
        if kept and not prefs["evidence"]:
            prefs["evidence"] = [kept[0]["evidence"][0]]
        if prefs.get("status") == "found" and not kept:
            prefs.update(status="not_found", value=None, evidence=[], type=None)
    return out


def _keep_rule(rule: dict, index, allowed, report) -> bool:
    rule["evidence"] = _check_evidence(rule.get("evidence"), index, allowed, report)
    if not rule["evidence"]:
        report.dropped.append(f"조건 '{rule.get('text')}': 근거 확인 실패")
        return False
    return True


# ---- 제외 조건 누락 감지 (E2E 12/20 N1) ----

_EXCLUSION_CUE = re.compile(
    r"(지원|신청|참여|선정)\s*[·ㆍ]?\s*(제외|제한|불가)|제외\s*대상|결격\s*사유|참여\s*제한"
)
_LINE_PREFIX = re.compile(r"^\[\d+:\d+\]\s*")
MAX_CUES = 8


def exclusion_cues(text: str) -> list[str]:
    """추출 입력에서 제외·제한 대상을 말하는 줄 (재추출 안내에 그대로 보여 준다)."""
    cues = []
    for line in text.splitlines():
        body = _LINE_PREFIX.sub("", line).strip()
        if body and _EXCLUSION_CUE.search(body):
            cues.append(f"- {line.strip()[:120]}")
            if len(cues) >= MAX_CUES:
                break
    return cues


def count_exclusions(out: dict) -> int:
    root = (out.get("eligibility_rules") or {}).get("root") or {}
    n = 0
    for item in root.get("items") or []:
        for r in item.get("rules", [item]):
            n += r.get("kind") == "exclusion"
    return n


VERIFIERS = {
    "basic": verify_basic,
    "eligibility": verify_eligibility,
    "evaluation": verify_evaluation,
    "template": verify_template,
    "documents": verify_documents,
}


# ---- 자격 조건 정규화 (FR-ELG-09) ----

_NUMERIC_UNITS = {
    "business_age_years": "year",
    "founder_age": "year",
    "annual_revenue": "won",
    "employee_count": "person",
}
_SET_OPS = ("eq", "neq", "in", "not_in")
MIN_WON = 1_000_000  # 이보다 작은 금액은 원 단위로 정규화되지 않은 것으로 본다 (예: "10" = 10억)


class _Invalid(Exception):
    pass


def _num(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise _Invalid("숫자가 아님")
    return v


def _check_numeric(rule: dict) -> None:
    op, v = rule.get("op"), rule.get("value")
    if op == "between":
        if not isinstance(v, list) or len(v) != 2:
            raise _Invalid("between은 [최소, 최대]")
        lo, hi = sorted(_num(x) for x in v)
        values = [lo, hi]
        rule["value"] = values
    elif op in ("lte", "gte", "eq", "neq"):
        values = [_num(v)]
    else:
        raise _Invalid(f"숫자 조건에 쓸 수 없는 연산자 {op}")
    if rule["field"] == "annual_revenue" and any(0 < x < MIN_WON for x in values):
        raise _Invalid("금액이 원 단위가 아님")
    if any(x < 0 for x in values):
        raise _Invalid("음수")
    rule["unit"] = _NUMERIC_UNITS[rule["field"]]


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else [v]


def _check_region(rule: dict) -> None:
    if rule.get("op") not in _SET_OPS:
        raise _Invalid("지역 조건 연산자")
    names = []
    for raw in _as_list(rule.get("value")):
        if not isinstance(raw, str):
            raise _Invalid("지역 값")
        n = normalize_area(raw)  # '시도' 또는 '시도 시군구'
        if n is None:
            raise _Invalid(f"모르는 지역 {raw}")
        names.extend(REGIONS if n == NATIONWIDE else [n])
    rule["value"] = list(dict.fromkeys(names))
    rule["unit"] = None


def _check_codes(rule: dict, allowed: set[str], what: str) -> None:
    if rule.get("op") not in _SET_OPS:
        raise _Invalid(f"{what} 연산자")
    values = _as_list(rule.get("value"))
    if not values or any(not isinstance(x, str) or x not in allowed for x in values):
        raise _Invalid(f"{what} 값")
    rule["value"] = values if rule["op"] in ("in", "not_in") else values[0]
    rule["unit"] = None


def _check_bool(rule: dict) -> None:
    if rule.get("op") not in ("eq", "neq") or not isinstance(rule.get("value"), bool):
        raise _Invalid("참/거짓 조건")
    rule["unit"] = None


def _check_custom_key(rule: dict) -> None:
    key = rule["custom_key"]
    spec = EXTRA_FIELDS[key]
    t = spec["type"]
    if key == "prior_support":  # 이력 유무로 비교 (값: true/false)
        _check_bool(rule)
    elif t == "boolean":
        _check_bool(rule)
    elif t in ("select", "multi"):
        _check_codes(rule, set(spec["options"]), key)
    elif t == "number":
        rule_copy = {**rule, "field": "employee_count"}  # 숫자 규칙 재사용
        _check_numeric(rule_copy)
        rule["value"] = rule_copy["value"]
        rule["unit"] = None
    else:
        raise _Invalid(f"정해진 키 형식 {key}")


# ---- 대표자 칸에 다른 사람 조건 (E2E 12/20 N14) ----
# "기숙사 이용근로자 만 19~39세"가 founder_age로 추출돼 대표자가 52세인 기업이 극복 불가가 됐다.
# 대표자 칸(founder_*)인데 문구에 근로자·직원 등이 있으면, 또는 근거 원문에만 있고 문구에
# 대표자가 없으면 코드로 비교하지 않고 직접 확인 조건으로 내린다.

_FOUNDER_FIELDS = {"founder_age", "founder_region"}
_OTHER_PERSON_RE = re.compile(r"근로자|직원|종업원|재직자|채용|피고용|인턴|연수생|팀원|구성원")


def _check_founder_subject(rule: dict) -> None:
    text = rule.get("text") or ""
    quotes = [ev.get("quote") or "" for ev in rule.get("evidence") or []]
    if _OTHER_PERSON_RE.search(text) or (
        "대표" not in text and any(_OTHER_PERSON_RE.search(q) for q in quotes)
    ):
        raise _Invalid("대표자가 아닌 사람(근로자·직원 등)의 조건")


def _validate(rule: dict) -> None:
    f = rule["field"]
    if f in _FOUNDER_FIELDS:
        _check_founder_subject(rule)
    if f in _NUMERIC_UNITS:
        _check_numeric(rule)
    elif f in ("region", "founder_region"):
        _check_region(rule)
    elif f == "company_size":
        _check_codes(rule, set(COMPANY_SIZES), "기업 규모")
    elif f == "industry":
        _check_codes(rule, set(KSIC_SECTIONS), "업종")
    elif f == "business_status":
        _check_codes(rule, set(BUSINESS_STATUS), "영업 상태")
    elif f == "is_pre_founder":
        _check_bool(rule)
    elif f == "custom":
        if rule.get("custom_key"):
            _check_custom_key(rule)
        else:
            rule.update(op=None, value=None, unit=None)
        return
    rule["custom_key"] = None
    rule["qualitative"] = False


def _downgrade(rule: dict, reason: str, report: VerifyReport) -> None:
    report.downgraded.append(f"조건 '{rule.get('text')}': {reason} → 직접 확인 조건으로")
    qualitative = rule["field"] == "industry" or bool(rule.get("qualitative"))
    rule.update(field="custom", custom_key=None, op=None, value=None, unit=None)
    rule["qualitative"] = qualitative


def _fix_remediation(rule: dict) -> None:
    rem = rule.get("remediation")
    if not rule.get("remediable"):
        rule["remediation"] = None
        return
    if rem is None:
        rule["remediable"] = False
        return
    if rem.get("deadline_type") == "date":
        try:
            date.fromisoformat(str(rem.get("deadline")))
        except ValueError:
            rem.update(deadline_type="text", deadline=None)
    else:
        rem["deadline"] = None


# ---- 협약일 기준 조건 (E2E 12/20 N9) ----
# "주민등록상 주소지가 경주시 (최종 합격자 협약일 기준)"처럼 협약일에 갖추면 되는 조건을 LLM이
# remediable=false로 내면, 전입 계획이 있어도 극복 불가가 된다. 옮기거나 바꿀 수 있는 필드만
# 보완 가능(기한: 협약 전)으로 바로잡는다. 나이·업력 등은 바꿀 수 없으므로 그대로 둔다.

_CHANGEABLE_FIELDS = {"region", "founder_region", "business_status"}
_AGREEMENT_RE = re.compile(r"협약[^.\n]{0,10}?(기준|현재|전까지|이전까지|까지|시점)")


def _mentions_agreement(rule: dict) -> bool:
    texts = [rule.get("text") or ""] + [ev.get("quote") or "" for ev in rule.get("evidence") or []]
    return any(_AGREEMENT_RE.search(t) for t in texts)


def _fix_agreement_remediable(rule: dict, agreement_ref: bool, report: VerifyReport) -> None:
    if rule.get("remediable") or rule.get("field") not in _CHANGEABLE_FIELDS:
        return
    if not (agreement_ref or _mentions_agreement(rule)):
        return
    rule["remediable"] = True
    rule["remediation"] = {
        "text": f"협약일 전까지 갖추면 인정 ({rule.get('text')})",
        "deadline_type": "before_agreement",
        "deadline": None,
    }
    report.downgraded.append(f"조건 '{rule.get('text')}': 협약일 기준이라 보완 가능으로 바꿈")


def normalize_rules(root: dict, report: VerifyReport, *, agreement_ref: bool = False) -> None:
    """agreement_ref: 공고의 판단 기준일이 협약일이면 True (모든 조건을 협약일에 본다)."""
    seen_rules: set[str] = set()
    seen_groups: set[str] = set()
    counter = {"r": 0, "g": 0}

    def unique(kind: str, current: str | None, seen: set[str]) -> str:
        if current and current not in seen:
            seen.add(current)
            return current
        while True:
            counter[kind] += 1
            candidate = f"{kind}{counter[kind]}"
            if candidate not in seen:
                seen.add(candidate)
                return candidate

    def fix(rule: dict) -> None:
        rule["id"] = unique("r", rule.get("id"), seen_rules)
        try:
            _validate(rule)
        except (_Invalid, KeyError) as e:
            _downgrade(rule, str(e), report)
        else:
            _fix_inverted(rule, report)
        _fix_agreement_remediable(rule, agreement_ref, report)
        _fix_remediation(rule)

    _lift_exclusions(root, report)
    for item in root.get("items") or []:
        if "rules" in item:
            item["id"] = unique("g", item.get("id"), seen_groups)
            for r in item["rules"]:
                fix(r)
        else:
            fix(item)
    _split_pre_founder_or(root, report, lambda: unique("r", None, seen_rules))
    _split_mixed_or(root, report)
    _drop_redundant_domestic(root, report)
    _scoped_custom_to_review(root, report)


# ---- OR 묶음 오용 (E2E 12/20 N6) ----
# 형식이 1단계라 "(개인: 19~39세 그리고 경주 주민) 또는 (팀: …)"를 못 담는다. LLM이 한 갈래의
# 필수 조건들을 "나이 OR 주소"로 묶으면 나이만 맞아도 통과해 주소 조건이 무시된다.
# 진짜 대안인 경우만 OR로 둔다: 같은 필드끼리, 창업 단계(예비창업자·업력·영업 상태)끼리,
# 직접 확인 조건이 섞인 경우(코드가 판단 못 함). 그 밖에 서로 다른 필수 조건이 섞이면
# 각각 최상위 AND로 꺼낸다. 창업 단계가 섞인 경우("예비창업자 또는 3년 이내 소상공인")는
# 진짜 대안일 수 있어 OR로 두고 경고만 남긴다.

_STAGE_FIELDS = {"is_pre_founder", "business_age_years", "business_status"}


def _family(rule: dict) -> str | None:
    """OR로 묶어도 되는 같은 종류. 키 없는 custom(직접 확인·정성)은 None."""
    f = rule.get("field")
    if f == "custom":
        key = rule.get("custom_key")
        return f"custom:{key}" if key else None
    return "stage" if f in _STAGE_FIELDS else f


# 신청 유형별 조건 (E2E 12/20 N15): "개인 신청자는 주소 경주시" OR "팀 신청자는 팀원 50% 청년"은
# 고를 수 있는 대안이 아니라 신청 유형마다 지켜야 하는 조건이다. OR로 두면 팀 조건이 판단 불가라
# 주소가 안 맞아도 묶음 전체가 판단 불가로 남는다. 문구가 서로 다른 신청 유형으로 시작하면 꺼낸다.
# "컨소시엄 구성 신청" / "1개사 단독 신청"처럼 유형 자체를 고르는 대안은 문구가 유형+조사로
# 시작하지 않아 그대로 둔다.
_APPLICANT_SCOPE_RE = re.compile(
    r"^\s*[\[(<]?\s*(개인\s*사업자|개인|팀|단체|법인|컨소시엄)\s*"
    r"(?:신청자|신청|참여자|지원자|신청\s*기업)?\s*"
    r"(?:는|은|의\s*경우|인\s*경우|일\s*경우|[:：])"
)
_SCOPE_ALIASES = {"단체": "팀"}


def _applicant_scopes(rules: list[dict]) -> list[str]:
    """OR 묶음의 조건들이 모두 신청 유형으로 시작하고 유형이 2개 이상이면 그 유형들. 아니면 []."""
    scopes: list[str] = []
    for r in rules:
        m = _APPLICANT_SCOPE_RE.match(r.get("text") or "")
        if not m:
            return []
        scope = re.sub(r"\s+", "", m.group(1))
        scopes.append(_SCOPE_ALIASES.get(scope, scope))
    unique = list(dict.fromkeys(scopes))
    return unique if len(unique) > 1 else []


# 기업 갈래의 필수 조건을 OR로 펼침 (페르소나 확인 12/24, 공고 118943):
# "경기도내 7년 이내 중소기업" 또는 "경기도내 창업예정자"를 [경기, 7년 이내, 중소기업, 예비창업자]
# 중 하나로 뽑으면 서울의 9년 차 기업도 통과한다. 소재지는 업력·규모의 대안이 아니므로, 소재지가
# 다른 종류의 기업 조건과 함께 있으면 기업 갈래는 "모두 만족"이다. 2단계를 못 담으므로
# 예비 OR (A 그리고 B) = (예비 OR A) 그리고 (예비 OR B)로 나눈다.

_DUTY_RE = re.compile(r"(?:하여|해|되어|돼|이어|여)야\s*(?:함|한다|합니다|하며|하고|됨|된다)")


def _is_pre_founder_rule(rule: dict) -> bool:
    return (
        rule.get("field") == "is_pre_founder"
        and rule.get("op") in ("eq", "neq")
        and (rule["op"] == "eq") == (rule.get("value") is True)
    )


def _split_pre_founder_or(root: dict, report: VerifyReport, new_rule_id: Callable[[], str]) -> None:
    items: list[dict] = []
    for item in root.get("items") or []:
        rules = item.get("rules") or []
        pre = [r for r in rules if _is_pre_founder_rule(r)]
        rest = [r for r in rules if not _is_pre_founder_rule(r)]
        by_family: dict[str, list[dict]] = {}
        for r in rest:
            if family := _family(r):
                by_family.setdefault(family, []).append(r)
        if not (item.get("op") == "OR" and pre and "region" in by_family and len(by_family) > 1):
            items.append(item)
            continue
        loose = [r for r in rest if _family(r) is None]
        # "…하여야 함"은 고를 수 있는 대안이 아니라 의무 → 따로, 사람 확인으로 (탈락시키지 않음)
        duties = [r for r in loose if _DUTY_RE.search(r.get("text") or "")]
        options = pre + [r for r in loose if r not in duties]
        for n, rules_of_family in enumerate(by_family.values()):
            shared = options
            if n:  # 조건 id는 공고 안에서 유일해야 한다
                shared = [{**copy.deepcopy(r), "id": new_rule_id()} for r in options]
            gid = item["id"] if n == 0 else f"{item['id']}_{n + 1}"
            items.append({**item, "id": gid, "rules": [*shared, *rules_of_family]})
        items.extend({**r, "qualitative": True} for r in duties)
        report.downgraded.append(
            f"그룹 {item.get('id')}: 기업이 모두 갖춰야 하는 조건이 '또는'으로 묶여 "
            "'예비창업자 또는 각 조건'으로 나눔"
        )
    root["items"] = items


# "국내 제조기업"을 제조업과 "국내 기업"으로 나누면 답할 수 없는 조건이 하나 남는다
# (페르소나 확인 12/24, 공고 128085). 같은 원문 줄을 근거로 한 다른 자격 조건이 있을 때만 뺀다.
_DOMESTIC_RE = re.compile(r"^\s*국내\s*(?:소재\s*)?(?:기업|사업자|업체)\s*$")


def _drop_redundant_domestic(root: dict, report: VerifyReport) -> None:
    def places(rule: dict) -> set[tuple]:
        return {
            (e.get("file_id"), e.get("page"), e.get("line"))
            for e in rule.get("evidence") or []
            if "국내" in (e.get("quote") or "")
        }

    items = root.get("items") or []
    kept = []
    for item in items:
        if (
            item.get("kind") == "eligibility"
            and _family(item) is None
            and _DOMESTIC_RE.match(item.get("text") or "")
            and any(
                o is not item and o.get("kind") == "eligibility" and places(o) & places(item)
                for o in items
            )
        ):
            report.downgraded.append(f"조건 '{item.get('text')}': 같은 문장의 다른 조건과 겹쳐 뺌")
            continue
        kept.append(item)
    root["items"] = kept


# 팀·컨소시엄 등 특정 신청 유형에만 해당하는 직접 확인 조건 (페르소나 확인 12/24, 공고 128437):
# 예/아니오로 물으면 개인 신청자가 "아니요"라고 답했을 때 공고 전체가 극복 불가가 된다.
# 기업 정보에 신청 유형이 없으므로 사람 확인으로 둔다.
_SCOPED_TEXT_RE = re.compile(
    r"^\s*[\[(<]?\s*(?:팀|단체|컨소시엄)\s*(?:신청자|신청|참여자|지원자|구성)?\s*"
    r"(?:는|은|이면|인\s*경우|일\s*경우|의\s*경우|시(?=\s|에)|[:：])"
)


def _scoped_custom_to_review(root: dict, report: VerifyReport) -> None:
    for item in root.get("items") or []:
        for r in item.get("rules", [item]):
            if (
                r.get("kind") == "eligibility"
                and _family(r) is None
                and not r.get("qualitative")
                and _SCOPED_TEXT_RE.match(r.get("text") or "")
            ):
                r["qualitative"] = True
                report.downgraded.append(
                    f"조건 '{r.get('text')}': 특정 신청 유형에만 해당해 사람 확인으로"
                )


def _split_mixed_or(root: dict, report: VerifyReport) -> None:
    items: list[dict] = []
    for item in root.get("items") or []:
        if "rules" not in item or item.get("op") != "OR":
            items.append(item)
            continue
        scopes = _applicant_scopes(item["rules"])
        if scopes:
            items.extend(item["rules"])
            report.downgraded.append(
                f"그룹 {item.get('id')}: 신청 유형별 조건({'·'.join(scopes)})이 '또는'으로 묶여 "
                "각각 따로 판정"
            )
            continue
        families = [_family(r) for r in item["rules"]]
        mixed = None not in families and len(set(families)) > 1
        if not mixed:
            items.append(item)
        elif "stage" in families:
            items.append(item)
            report.downgraded.append(
                f"그룹 {item.get('id')}: 창업 단계와 다른 조건이 '또는'으로 묶임 → 원문 확인 필요"
            )
        else:
            items.extend(item["rules"])
            texts = ", ".join(f"'{r.get('text')}'" for r in item["rules"])
            report.downgraded.append(
                f"그룹 {item.get('id')}: 서로 다른 필수 조건({texts})이 "
                "'또는'으로 묶여 각각 따로 판정"
            )
    root["items"] = items


# ---- 뒤집힌 조건 바로잡기 (E2E 2026-12-19 E2) ----
# LLM이 "휴·폐업이면 불가"를 exclusion + not_in [휴업, 폐업]처럼 부정을 두 번 써서 뽑으면
# 영업 중·개업 전 기업이 모두 탈락한다. 뜻이 분명한 경우만 고친다.

_SUSPENDED_WORDS = re.compile(r"휴업|휴[·ㆍ‧∙・.,/ ]?폐업|휴폐업")
_CLOSED_WORDS = re.compile(r"폐업")
# 참이면 나쁜 상태인 정해진 키: 이 값이 참인 기업만 지원하는 공고는 없다
_BAD_WHEN_TRUE = ("tax_delinquent", "participation_restricted")


def _fix_inverted(rule: dict, report: VerifyReport) -> None:
    before = (rule.get("op"), rule.get("value"))
    if rule["field"] == "business_status" and rule["kind"] == "exclusion":
        _fix_status_exclusion(rule)
    elif rule["field"] == "industry" and rule["kind"] == "exclusion":
        _fix_industry_exclusion(rule)
    elif rule["field"] == "custom" and rule.get("custom_key") in _BAD_WHEN_TRUE:
        _fix_bad_flag(rule)
    if (rule.get("op"), rule.get("value")) != before:
        report.downgraded.append(
            f"조건 '{rule.get('text')}': 뒤집힌 비교({before[0]} {before[1]})를 "
            f"{rule['op']} {rule['value']}로 바로잡음"
        )


def _fix_status_exclusion(rule: dict) -> None:
    """제외 조건이 말하는 휴업·폐업이 실제로 제외되도록. '영업 중 제외'처럼 뜻이 다른 건 그대로."""
    text = rule.get("text") or ""
    named = []
    if _SUSPENDED_WORDS.search(text):
        named.append("suspended")
    if _CLOSED_WORDS.search(text):
        named.append("closed")
    if not named:
        return
    values = _as_list(rule.get("value"))
    op = rule.get("op")
    if op in ("in", "eq"):
        excluded = set(values)
    else:  # not_in / neq: 나열하지 않은 상태가 제외됨
        excluded = set(BUSINESS_STATUS) - set(values)
    if excluded & set(named):
        return  # 이미 휴·폐업을 제외하고 있음
    rule["op"], rule["value"] = "in", named


# "제조업이 아닌 기업 제외", "제조업 외 업종 제외"는 not_in이 맞다
_EXCEPT_RE = re.compile(
    r"아닌|아니|않는|않은|이외|(?:업|업종|기업)\s*외(?:의|에|\s|$)|[을를]\s*제외한|만\s*(?:지원|신청|참여|가능)"
)


def _fix_industry_exclusion(rule: dict) -> None:
    """도·소매업 제외를 not_in [G]로 뽑으면 다른 업종이 모두 탈락한다 (공고 121175)."""
    if rule.get("op") not in ("not_in", "neq"):
        return
    texts = [rule.get("text") or ""] + [e.get("quote") or "" for e in rule.get("evidence") or []]
    if any(_EXCEPT_RE.search(t) for t in texts):
        return
    rule["op"], rule["value"] = "in", _as_list(rule.get("value"))


def _fix_bad_flag(rule: dict) -> None:
    """체납·참여 제한: 제외 조건은 '참이면 제외', 자격 조건은 '거짓이어야 함'."""
    op, value = rule.get("op"), rule.get("value")
    if op not in ("eq", "neq") or not isinstance(value, bool):
        return
    means_true = (op == "eq") == value  # 이 조건이 가리키는 상태가 '참'인가
    wanted = rule["kind"] == "exclusion"
    if means_true != wanted:
        rule["op"], rule["value"] = "eq", wanted


def _lift_exclusions(root: dict, report: VerifyReport) -> None:
    """제외 조건은 하나라도 해당하면 탈락이라 OR 묶음에 넣으면 판정이 틀린다.

    LLM이 제외 조건을 그룹으로 묶어도 각각 최상위(AND)로 꺼낸다.
    남은 그룹이 1개 조건뿐이면 그룹을 푼다.
    """
    items: list[dict] = []
    lifted = 0
    for item in root.get("items") or []:
        if "rules" not in item:
            items.append(item)
            continue
        keep = [r for r in item["rules"] if r.get("kind") != "exclusion"]
        moved = [r for r in item["rules"] if r.get("kind") == "exclusion"]
        lifted += len(moved)
        if len(keep) == 1:
            items.append(keep[0])
        elif keep:
            items.append({**item, "rules": keep})
        items.extend(moved)
    if lifted:
        report.downgraded.append(f"그룹 안 제외 조건 {lifted}개를 각각 따로 판정하도록 꺼냄")
    root["items"] = items
