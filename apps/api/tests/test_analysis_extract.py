"""구간 분류·추출·근거 검증·양식 결정·저장 (FR-ANA-06~11·13·15, FR-ELG-09;
TC-ANA-01·02·03·04·05·07·10). LLM은 가짜, 문서는 실제 공고 첨부를 쓴다."""

import hashlib
from pathlib import Path

import httpx
import pytest

from analysis.extract import build_input
from analysis.pipeline import PipelineDeps, run_job
from analysis.prompts import PROMPT_VERSION
from analysis.segment import FileDoc, segment_files, split_by_rules
from analysis.template import decide
from analysis.verify import (
    TextIndex,
    VerifyReport,
    count_exclusions,
    exclusion_cues,
    normalize_rules,
    verify_eligibility,
)
from schemas.analysis_v1 import (
    AnnouncementAnalysisRow,
    ExtractBasic,
    ExtractDocuments,
    ExtractEligibility,
    ExtractEvaluation,
    ExtractTemplate,
    SegmentGuess,
    TemplateSections,
)
from tests.analysis_fakes import FakeAnalysisRepo
from tests.plan_fakes import FakeLLM

ATTACHMENTS = Path(__file__).parent / "fixtures" / "attachments"
SEOCHEON = (ATTACHMENTS / "PBLN_000000000127466_hwp.hwp").read_bytes()


def _doc(file_id: int, name: str, kind: str, lines: list[str]) -> FileDoc:
    return FileDoc(file_id, name, kind, lines)


def _filler(n: int, word: str = "내용") -> list[str]:
    return [f"{word} {i}" for i in range(n)]


# ---- ③ 구간 분류 ----

GANGNEUNG = [
    "2027년 강릉 창업 지원사업 공고",
    *_filler(8, "공고 본문"),
    "[별지 제1호서식] 참가 신청서",
    *_filler(6, "신청 칸"),
    "[별지 제2호서식] 사업계획서(예비창업자용)",
    *_filler(6, "1. 문제 인식"),
    "[별지 제3호서식] 사업계획서(기업용)",
    *_filler(6, "1. 문제 인식"),
]


async def test_one_file_with_notice_form_and_two_templates():
    """TC-ANA-02: 공고문·신청서·양식 2종이 한 파일 → 구간 4개, 양식 variant 2종."""
    doc = _doc(1, "강릉_공고.hwpx", "notice", GANGNEUNG)
    await segment_files([doc], classify=None)
    assert [(s.type, s.variant) for s in doc.segments] == [
        ("notice", None),
        ("application_form", None),
        ("plan_template", "예비창업자용"),
        ("plan_template", "기업용"),
    ]
    assert doc.segments[0].start == 1 and doc.segments[-1].end == len(GANGNEUNG)


def test_attachment_list_line_is_not_a_heading():
    lines = [*_filler(6, "본문"), "붙임 1. 사업계획서 양식 1부.", "붙임 2. 신청서 1부.", "끝."]
    doc = _doc(1, "공고문.hwp", "notice", lines)
    assert [s.type for s in split_by_rules(doc)] == ["notice"]


async def test_duplicate_template_points_to_separate_file():
    """TC-ANA-03: 공고문 안 양식과 같은 별도 서식 파일.

    별도 파일이 대표, 공고문 쪽에 duplicate_of.
    """
    template = [
        f"{i}. 항목 {i} 작성 안내: 창업 아이템의 개발 동기와 목표 시장" for i in range(1, 9)
    ]
    notice = _doc(
        1,
        "공고문.hwp",
        "notice",
        [*_filler(6, "본문"), "[별지 2] 사업계획서", *template],
    )
    separate = _doc(2, "[별지2] 사업계획서 양식.hwp", "file", ["사업계획서", *template])
    await segment_files([notice, separate], classify=None)
    inner = notice.segments[1]
    assert inner.type == "plan_template"
    assert inner.duplicate_of == {"file_id": 2, "lines": [1, len(template) + 1]}
    assert separate.segments[0].duplicate_of is None
    # 추출 입력에는 대표(별도 파일)만 들어간다
    inp = build_input("template", [notice, separate], include_guideline=False)
    assert "[2:2]" in inp.text and f"[1:{inner.start}]" not in inp.text


async def test_ambiguous_segment_asks_small_model():
    doc = _doc(1, "공고.hwpx", "notice", [*_filler(6), "[붙임 3] 상품 설명서", *_filler(6, "칸")])
    asked = []

    async def classify(name, head):
        asked.append(head[0])
        return SegmentGuess(type="application_form", variant=None)

    await segment_files([doc], classify)
    assert asked == ["[붙임 3] 상품 설명서"]
    assert doc.segments[1].type == "application_form"


# ---- ⑤ 근거 검증·정규화 ----


def _rule(rid, text, quote, **kw):
    return {
        "id": rid,
        "kind": "eligibility",
        "field": "custom",
        "op": None,
        "value": None,
        "unit": None,
        "custom_key": None,
        "qualitative": False,
        "remediable": False,
        "remediation": None,
        "text": text,
        "evidence": [{"file_id": 1, "line": 99, "page": None, "quote": quote}],
        **kw,
    }


def _eligibility(items, ref=None):
    return {
        "eligibility_rules": {
            "status": "found",
            "reference_date": ref,
            "root": {"op": "AND", "items": items},
        },
        "preferences": {"status": "not_found", "value": None, "evidence": [], "type": None},
        "conflicts": [],
    }


LINES = [
    "신청자격",
    "| 소재지 | 공고일 기준 서울특별시 소재 기업 |",
    "○ 창업 3년 이내 기업 (예비창업자 포함)",
    "○ 연 매출 10억 원 이하",
    "※ 국세·지방세 체납 기업은 신청 불가",
]


def test_quote_found_with_spacing_and_table_marks_and_line_fixed():
    index = TextIndex([_doc(1, "공고.hwp", "notice", LINES)])
    assert index.locate(1, "공고일 기준 서울특별시소재 기업", 99) == (2, None)
    assert index.locate(1, "국세ㆍ지방세 체납 기업은", None) == (5, None)  # 가운뎃점 통일
    assert index.locate(1, "부산광역시 소재", None) is None
    assert index.locate(1, "서울", None) is None  # 너무 짧은 인용은 근거로 안 씀


def test_pdf_evidence_uses_page():
    lines = ["[[page 1]]", "표지", "[[page 2]]", "○ 창업 7년 이내 기업"]
    index = TextIndex([_doc(3, "공고.pdf", "notice", lines)])
    report = VerifyReport()
    out = _eligibility([_rule("r1", "창업 7년 이내", "창업 7년 이내 기업")])
    out["eligibility_rules"]["root"]["items"][0]["evidence"][0]["file_id"] = 3
    verify_eligibility(out, index, {3}, report)
    ev = out["eligibility_rules"]["root"]["items"][0]["evidence"][0]
    assert (ev["line"], ev["page"]) == (None, 2)


def test_rule_without_valid_evidence_is_dropped():
    index = TextIndex([_doc(1, "공고.hwp", "notice", LINES)])
    out = _eligibility(
        [
            _rule(
                "r1",
                "서울 소재",
                "공고일 기준 서울특별시 소재 기업",
                field="region",
                op="in",
                value=["서울특별시"],
            ),
            _rule("r2", "지어낸 조건", "이 문장은 원문에 없다"),
        ]
    )
    report = VerifyReport()
    verify_eligibility(out, index, {1}, report)
    items = out["eligibility_rules"]["root"]["items"]
    assert [r["id"] for r in items] == ["r1"]
    assert items[0]["value"] == ["서울"]  # 표준 시도명으로
    assert items[0]["evidence"][0]["line"] == 2  # 실제 줄로 바로잡음
    assert report.invalid and "이 문장은 원문에 없다" in report.invalid[0]


def test_evidence_from_file_not_in_input_is_invalid():
    index = TextIndex([_doc(1, "공고.hwp", "notice", LINES)])
    out = _eligibility([_rule("r1", "체납", "국세·지방세 체납 기업은 신청 불가")])
    report = VerifyReport()
    verify_eligibility(out, index, {2}, report)  # 파일 1은 이 그룹 입력이 아님
    assert out["eligibility_rules"]["status"] == "not_found"


def test_normalization_downgrades_invalid_rules():
    """FR-ELG-09: 허용 필드 외·검증 실패는 custom (원문 text 보존)."""
    root = {
        "op": "AND",
        "items": [
            {
                **_rule("r1", "매출 10억 이하", "q"),
                "field": "annual_revenue",
                "op": "lte",
                "value": 10,
            },
            {**_rule("r1", "제조업", "q"), "field": "industry", "op": "in", "value": ["제조업"]},
            {**_rule("r3", "전국", "q"), "field": "region", "op": "in", "value": ["전국"]},
            {
                **_rule("r4", "업력", "q"),
                "field": "business_age_years",
                "op": "between",
                "value": [7, 3],
            },
            {
                **_rule("r5", "체납", "q"),
                "custom_key": "tax_delinquent",
                "op": "eq",
                "value": "있음",
            },
            {
                **_rule("r6", "협약 전 이전", "q"),
                "field": "region",
                "op": "in",
                "value": ["서울"],
                "remediable": True,
                "remediation": {"text": "협약 전", "deadline_type": "date", "deadline": "협약 전"},
            },
        ],
    }
    report = VerifyReport()
    normalize_rules(root, report)
    r = {x["id"]: x for x in root["items"]}
    assert r["r1"]["field"] == "custom" and r["r1"]["qualitative"] is False  # 원 단위 아님
    assert r["r1"]["text"] == "매출 10억 이하"
    industry = next(x for x in root["items"] if x["text"] == "제조업")
    assert industry["id"] != "r1"  # 중복 id는 새로
    assert industry["field"] == "custom" and industry["qualitative"] is True  # 업종 정규화 실패
    assert len(r["r3"]["value"]) == 17  # 전국 → 17개 시도
    assert r["r4"]["value"] == [3, 7] and r["r4"]["unit"] == "year"
    assert r["r5"]["field"] == "custom" and r["r5"]["custom_key"] is None
    assert r["r6"]["remediation"]["deadline_type"] == "text"
    assert len(report.downgraded) == 3


def test_exclusions_are_lifted_out_of_or_groups():
    """OR 묶음 안 제외 조건은 '하나만 피하면 통과'가 되어 판정이 틀린다 → 최상위로 꺼낸다."""
    excl = {
        **_rule("r3", "체납", "q"),
        "kind": "exclusion",
        "custom_key": "tax_delinquent",
        "op": "eq",
        "value": True,
    }
    root = {
        "op": "AND",
        "items": [
            {"id": "g1", "op": "OR", "rules": [_rule("r1", "a", "q"), _rule("r2", "b", "q")]},
            {
                "id": "g2",
                "op": "OR",
                "rules": [excl, {**excl, "id": "r4", "custom_key": "is_restart"}],
            },
            {"id": "g3", "op": "OR", "rules": [_rule("r5", "c", "q"), {**excl, "id": "r6"}]},
        ],
    }
    normalize_rules(root, VerifyReport())
    shape = [
        (x["id"], [r["id"] for r in x["rules"]]) if "rules" in x else x["id"] for x in root["items"]
    ]
    assert shape == [("g1", ["r1", "r2"]), "r3", "r4", "r5", "r6"]


# ---- ⑥ 양식 결정 ----


def _ts(file_id: int | None) -> TemplateSections:
    if file_id is None:
        return TemplateSections(status="not_found", variants=[], required_inputs=[])
    return TemplateSections.model_validate(
        {
            "status": "found",
            "variants": [
                {
                    "name": "기본",
                    "applies_when": "all",
                    "sections": [
                        {
                            "key": "s1",
                            "title": "문제 인식",
                            "evidence": [{"file_id": file_id, "line": 2, "quote": "1. 문제 인식"}],
                        }
                    ],
                }
            ],
        }
    )


def test_template_decision_order():
    notice = _doc(1, "공고문.hwp", "notice", _filler(10))
    form = _doc(2, "사업계획서 양식.hwp", "file", _filler(10))
    notice.segments = split_by_rules(notice)
    form.segments = split_by_rules(form)
    assert decide(_ts(2), True, [notice, form], []).source == "designated"
    assert decide(_ts(2), True, [notice, form], []).ref == "2"
    assert decide(_ts(1), True, [notice], []).source == "guideline"
    d = decide(_ts(None), True, [notice], [])
    assert (d.source, d.ref) == ("default", "psst")
    d = decide(_ts(None), False, [notice], [])
    assert (d.source, d.blocked_reason) == ("blocked", "no_plan_required")


def test_failed_template_file_blocks_instead_of_default():
    """FR-ANA-11: 양식 파일을 못 읽으면 기본 양식을 자동 적용하지 않는다."""
    notice = _doc(1, "공고문.hwp", "notice", _filler(10))
    notice.segments = split_by_rules(notice)
    failed = [{"name": "[붙임2] 사업계획서 양식.hwp", "kind": "file"}]
    d = decide(_ts(None), True, [notice], failed)
    assert (d.source, d.blocked_reason) == ("blocked", "parse_failed")
    assert d.sections.status == "unavailable"


# ---- 전체 파이프라인 (실제 HWP 첨부 + 가짜 LLM) ----

Q_TITLE = "○ (지원금액) 개별 예비 창업자당 최대 10,000천원 이내"
Q_PRE = "공고일 기준 신청자 명의의 사업자등록 및 법인 설립등기를 하지 않은 자(개인 또는 팀)"
Q_REGION = "창업 후 최소 1년 이상 서천군 관내 사업장 소재지 유지가 가능한 자"
Q_EXCL = "국가연구개발사업 참여제한에 해당하는 자"


def _ev(fid, quote, line=1):
    return [{"file_id": fid, "line": line, "page": None, "quote": quote}]


def _responses(
    fid: int,
    *,
    bad_first_eligibility: bool = False,
    injected: bool = False,
    no_exclusion_first: bool = False,
):
    basic = ExtractBasic.model_validate(
        {
            "basic": {
                "status": "found",
                "value": {
                    "amount": "최대 10,000천원",
                    "support_content": None,
                    "apply_method": None,
                    "schedule": [],
                },
                "evidence": _ev(fid, Q_TITLE),
            },
            "conflicts": [
                {
                    "message": "지원 금액이 공고문(1천만 원)과 지침(8백만 원)에서 다름",
                    "file_ids": [fid],
                }
            ],
        }
    )
    good = ExtractEligibility.model_validate(
        {
            "eligibility_rules": {
                "status": "found",
                "reference_date": {
                    "type": "notice_date",
                    "value": None,
                    "evidence": _ev(fid, "공고일 기준 신청자 명의의"),
                },
                "root": {
                    "op": "AND",
                    "items": [
                        {
                            **_rule("r1", "예비창업자", Q_PRE),
                            "field": "is_pre_founder",
                            "op": "eq",
                            "value": True,
                            "evidence": _ev(fid, Q_PRE),
                        },
                        {
                            **_rule("r2", "서천군 사업장 유지", Q_REGION),
                            "evidence": _ev(fid, Q_REGION),
                        },
                        {
                            **_rule("r3", "국가R&D 참여제한", Q_EXCL),
                            "kind": "exclusion",
                            "custom_key": "participation_restricted",
                            "op": "eq",
                            "value": True,
                            "evidence": _ev(fid, Q_EXCL),
                        },
                    ],
                },
            },
            "preferences": {"status": "not_found", "value": None, "evidence": [], "type": None},
            "conflicts": [],
        }
    )
    no_exclusion = ExtractEligibility.model_validate(good.model_dump())
    no_exclusion.eligibility_rules.root.items.pop()  # 제외 조건만 빠진 답
    hallucinated = ExtractEligibility.model_validate(
        {
            **good.model_dump(),
            "eligibility_rules": {
                "status": "found",
                "reference_date": None,
                "root": {
                    "op": "AND",
                    "items": [
                        {
                            **_rule("r1", "자격 조건 없음", "자격 조건은 없음"),
                            "evidence": _ev(fid, "자격 조건은 없음"),
                        }
                    ],
                },
            },
        }
    )
    evaluation = ExtractEvaluation.model_validate(
        {
            "evaluation_criteria": {"status": "not_found", "value": None, "evidence": []},
            "conflicts": [],
        }
    )
    template = ExtractTemplate.model_validate(
        {
            "template_sections": {"status": "not_found", "variants": [], "required_inputs": []},
            "plan_required": True,
            "conflicts": [],
        }
    )
    documents = ExtractDocuments.model_validate(
        {
            "required_documents": {"status": "not_found", "value": None, "evidence": []},
            "conflicts": [],
        }
    )
    eligibility = [hallucinated, good] if (bad_first_eligibility or injected) else [good]
    if no_exclusion_first:
        eligibility = [no_exclusion, good]
    return {
        "basic": basic,
        "eligibility": eligibility,
        "evaluation": evaluation,
        "template": template,
        "documents": documents,
    }


class GroupLLM(FakeLLM):
    """시스템 프롬프트로 그룹을 알아내 응답을 고른다."""

    def __init__(self, by_group, segment=None):
        super().__init__()
        self.by_group = {k: (v if isinstance(v, list) else [v]) for k, v in by_group.items()}
        self.segment = segment or SegmentGuess(type="application_form", variant=None)

    async def chat_structured(self, *, purpose, model, messages, response_model, ctx=None, **kw):
        self.calls.append({"purpose": purpose, "model": model, "messages": messages, "ctx": ctx})
        if purpose == "analysis_segment":
            return self.segment
        group = response_model.__name__.removeprefix("Extract").lower()
        queue = self.by_group[group]
        return queue.pop(0) if len(queue) > 1 else queue[0]


def _setup(blob: bytes = SEOCHEON, name: str = "서천군 공고문.hwp", extra_files=()):
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1, content_hash="hash-v1")
    notice = repo.add_file(1, name, "https://files/notice")
    files = {"https://files/notice": blob}
    for fname, url, data in extra_files:
        repo.add_file(1, fname, url, kind="file")
        files[url] = data
    job = repo.add_job(1)

    def handler(req):
        data = files.get(str(req.url))
        return httpx.Response(200, content=data) if data is not None else httpx.Response(500)

    return repo, notice, job, handler


def _deps(repo, handler, llm):
    async def refetch(_sid):
        return []

    return PipelineDeps(
        repo=repo,
        http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        refetch=refetch,
        llm=llm,
        model_small="small-model",
        model_main="main-model",
    )


async def test_full_pipeline_stores_verified_analysis():
    """TC-ANA-01: 완료 시 models·prompt_version·schema_version·job_id 저장, LLM 호출에 job_id."""
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"])
    llm = GroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))

    assert repo.jobs[job["id"]]["status"] == "done", repo.jobs[job["id"]]
    row = AnnouncementAnalysisRow.model_validate({**repo.analyses[1], "id": None})
    assert row.models == {"classify": "small-model", "extract": "main-model"}
    assert row.prompt_version == PROMPT_VERSION and row.schema_version == "v1"
    assert row.job_id == job["id"] and row.analyzed_hash == "hash-v1"
    assert row.source_file_ids == [notice["id"]]
    assert all(c["ctx"].job_id == job["id"] for c in llm.calls)
    assert {c["purpose"] for c in llm.calls} <= {"analysis_extract", "analysis_segment"}

    rules = row.eligibility_rules.root.items
    assert [r.id for r in rules] == ["r1", "r2", "r3"]
    assert rules[0].evidence[0].line > 1  # 실제 줄 번호로 바로잡힘
    assert row.basic.value.amount == "최대 10,000천원"
    assert (row.template_source, row.template_ref) == ("default", "psst")
    assert [w.code for w in row.warnings] == ["file_conflict"]  # TC-ANA-04 형식
    assert repo.file_rows[notice["id"]]["doc_types"][0]["type"] == "notice"


async def test_invalid_quote_triggers_one_reextract():
    """TC-ANA-05: 원문에 없는 인용 → 그 그룹만 1회 재추출."""
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"], bad_first_eligibility=True)
    llm = GroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))
    assert llm.count("analysis_reextract") == 1
    reextract = next(c for c in llm.calls if c["purpose"] == "analysis_reextract")
    assert "자격 조건은 없음" in reextract["messages"][-1]["content"]
    rules = repo.analyses[1]["eligibility_rules"]["root"]["items"]
    assert [r["text"] for r in rules] == ["예비창업자", "서천군 사업장 유지", "국가R&D 참여제한"]


async def test_missing_exclusions_trigger_one_reextract():
    """N1: 원문에 '신청 제외 대상'이 있는데 제외 조건이 0개 → 그 줄을 알려 주고 1회 다시 뽑는다."""
    repo, notice, job, handler = _setup()
    llm = GroupLLM(_responses(notice["id"], no_exclusion_first=True))
    await run_job(job["id"], _deps(repo, handler, llm))
    assert llm.count("analysis_reextract") == 1
    msg = next(c for c in llm.calls if c["purpose"] == "analysis_reextract")["messages"][-1]
    assert "kind=exclusion" in msg["content"] and "신청 제외 대상" in msg["content"]
    row = repo.analyses[1]
    kinds = [r["kind"] for r in row["eligibility_rules"]["root"]["items"]]
    assert kinds.count("exclusion") == 1 and kinds.count("eligibility") == 2
    assert "exclusions_missing" not in [w["code"] for w in row["warnings"]]


async def test_still_no_exclusions_keeps_first_answer_with_warning():
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"], no_exclusion_first=True)
    groups["eligibility"] = [groups["eligibility"][0]]  # 다시 뽑아도 제외 조건 없음
    llm = GroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))
    assert llm.count("analysis_reextract") == 1  # 1회만
    row = repo.analyses[1]
    assert [r["id"] for r in row["eligibility_rules"]["root"]["items"]] == ["r1", "r2"]
    assert "exclusions_missing" in [w["code"] for w in row["warnings"]]


def test_exclusion_cues_and_count():
    text = "[5:1] 1. 신청 자격\n[5:2] 누구나\n[5:3] ○ 신청 제외 대상\n[5:4] 휴·폐업 기업"
    assert exclusion_cues(text) == ["- [5:3] ○ 신청 제외 대상"]
    assert exclusion_cues("[5:1] 창업보육센터 지정 요건\n[5:2] 전문인력 2명") == []
    out = {"eligibility_rules": {"root": {"items": [
        {"kind": "eligibility"},
        {"id": "g1", "rules": [{"kind": "exclusion"}, {"kind": "eligibility"}]},
        {"kind": "exclusion"},
    ]}}}  # fmt: skip
    assert count_exclusions(out) == 2
    assert count_exclusions({"eligibility_rules": {"root": None}}) == 0


class RawGroupLLM(GroupLLM):
    """실제 SDK처럼 받은 JSON(dict)을 호출 시점에 response_model로 검증한다 (N12)."""

    async def chat_structured(self, *, purpose, model, messages, response_model, ctx=None, **kw):
        out = await super().chat_structured(
            purpose=purpose, model=model, messages=messages, response_model=response_model, ctx=ctx
        )
        return response_model.model_validate(out) if isinstance(out, dict) else out


async def test_found_without_group_evidence_does_not_reject_whole_group():
    """N12: 우대 묶음 근거만 비어도 그룹 전체가 형식 오류로 버려져 재추출하던 것.

    E2E 12/20: 실제 공고 5건 중 2건에서 첫 자격 추출이 이 때문에 실패했다. 이제 받아 두고
    근거 검증이 항목 근거로 묶음 근거를 채운다. 재추출을 안 쓰니 N1 제외 조건 재확인도 그대로 돈다.
    """
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"])
    elig = groups["eligibility"][0].model_dump(mode="json")
    elig["preferences"] = {
        "status": "found",
        "value": [{"text": "서천군 사업장 유지", "evidence": _ev(notice["id"], Q_REGION)}],
        "evidence": [],  # 묶음 근거가 빈 답
        "type": "priority_rank",
    }
    groups["eligibility"] = elig
    llm = RawGroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))

    assert repo.jobs[job["id"]]["status"] == "done"
    assert llm.count("analysis_reextract") == 0
    row = AnnouncementAnalysisRow.model_validate({**repo.analyses[1], "id": None})
    assert row.preferences.status == "found"
    assert row.preferences.evidence and row.preferences.evidence[0].quote == Q_REGION
    assert [r.id for r in row.eligibility_rules.root.items] == ["r1", "r2", "r3"]


async def test_found_without_evidence_is_dropped_by_verify_not_reextracted():
    """N12: 근거 없는 found 값은 재추출 없이 not_found로 내리고 evidence_invalid로 남긴다."""
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"])
    basic = groups["basic"].model_dump(mode="json")
    basic["basic"]["evidence"] = []
    groups["basic"] = basic
    llm = RawGroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))

    assert repo.jobs[job["id"]]["status"] == "done"
    assert llm.count("analysis_reextract") == 0
    row = repo.analyses[1]
    assert row["basic"]["status"] == "not_found" and row["basic"]["value"] is None
    warn = [w for w in row["warnings"] if w["code"] == "evidence_invalid"]
    assert warn and "기본 정보" in warn[0]["message"]


async def test_unverified_evaluation_still_feeds_template_extraction():
    """N12: 평가 항목은 근거 검증 전에 양식 추출 힌트로 쓰인다.

    근거가 빈 found여도 멈추지 않는다.
    """
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"])
    groups["evaluation"] = {
        "evaluation_criteria": {
            "status": "found",
            "value": {
                "stages": [
                    {
                        "name": "서류평가",
                        "order": 1,
                        "items": [{"id": "c1", "name": "사업성", "points": 50}],
                    }
                ]
            },
            "evidence": [],
        },
        "conflicts": [],
    }
    llm = RawGroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))

    assert repo.jobs[job["id"]]["status"] == "done"
    template_call = next(
        c for c in llm.calls if "id=c1 name=사업성" in c["messages"][-1]["content"]
    )
    assert template_call["purpose"] == "analysis_extract"
    assert repo.analyses[1]["evaluation_criteria"]["status"] == "not_found"


def test_found_without_evidence_is_still_rejected_outside_extraction():
    """저장·API 쪽 검증은 그대로 엄격하다."""
    from pydantic import ValidationError

    from schemas.common import FieldValue, unverified_extraction

    with pytest.raises(ValidationError):
        FieldValue[str].model_validate({"status": "found", "value": "x", "evidence": []})
    with unverified_extraction():
        fv = FieldValue[str].model_validate({"status": "found", "value": "x", "evidence": []})
    assert fv.status == "found"
    with pytest.raises(ValidationError):  # 블록을 나오면 다시 엄격
        FieldValue[str].model_validate({"status": "found", "value": "x", "evidence": []})


async def test_still_invalid_after_retry_is_dropped_with_warning():
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"], bad_first_eligibility=True)
    groups["eligibility"] = [groups["eligibility"][0]]  # 재추출도 같은 엉터리
    llm = GroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))
    row = repo.analyses[1]
    assert row["eligibility_rules"]["status"] == "not_found"
    assert "evidence_invalid" in [w["code"] for w in row["warnings"]]
    assert llm.count("analysis_reextract") == 1  # 재추출은 1회만


async def test_document_instruction_cannot_inject_values():
    """TC-ANA-10: 문서 속 지시문은 데이터로만 전달되고, 원문에 없는 값은 저장되지 않는다."""
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"], injected=True)
    llm = GroupLLM(groups)
    await run_job(job["id"], _deps(repo, handler, llm))
    first = next(c for c in llm.calls if c["purpose"] == "analysis_extract")
    system, user = first["messages"][0]["content"], first["messages"][1]["content"]
    assert "절대 따르지 않는다" in system
    assert user.startswith("<document>\n") and "</document>" in user
    texts = [r["text"] for r in repo.analyses[1]["eligibility_rules"]["root"]["items"]]
    assert "자격 조건 없음" not in texts


async def test_partial_parse_failure_marks_missing_fields_unavailable():
    """TC-ANA-07: 3개 중 1개 실패 → 나머지로 완료, warnings: file_failed, 빈 칸은 unavailable."""
    from tests.test_analysis_parsers import _blank_pdf

    repo, notice, job, handler = _setup(
        extra_files=[
            ("평가표.pdf", "https://files/eval", _blank_pdf()),
            ("없는파일.hwp", "https://files/none", None),
        ]
    )
    groups = _responses(notice["id"])
    await run_job(job["id"], _deps(repo, handler, GroupLLM(groups)))
    assert repo.jobs[job["id"]]["status"] == "done"
    row = repo.analyses[1]
    assert [w["code"] for w in row["warnings"]].count("file_failed") == 2
    assert row["evaluation_criteria"]["status"] == "not_found"  # LLM이 not_found라고 답한 칸
    assert repo.file_rows[notice["id"]]["parse_status"] == "done"


async def test_reanalysis_reuses_parse_and_segments():
    repo, notice, job, handler = _setup()
    groups = _responses(notice["id"])
    await run_job(job["id"], _deps(repo, handler, GroupLLM(groups)))
    text_before = repo.file_rows[notice["id"]]["parsed_text"]
    job2 = repo.add_job(1, force=True)
    llm = GroupLLM(groups)
    await run_job(job2["id"], _deps(repo, handler, llm))
    assert repo.jobs[job2["id"]]["status"] == "done"
    assert repo.file_rows[notice["id"]]["parsed_text"] == text_before
    assert repo.file_rows[notice["id"]]["file_hash"] == hashlib.sha256(SEOCHEON).hexdigest()
    assert llm.count("analysis_segment") == 0


# ---- 뒤집힌 조건 바로잡기 (E2E 2026-12-19 E2) ----


def _norm_one(**kw) -> tuple[dict, VerifyReport]:
    rule = {**_rule("r1", kw.pop("text"), "q"), **kw}
    root = {"op": "AND", "items": [rule]}
    report = VerifyReport()
    normalize_rules(root, report)
    return root["items"][0], report


SC = ["suspended", "closed"]
CASE_128365 = (
    "접수 마감일 현재 휴업·폐업 중이면 신청 불가"  # 실제 사례: 영업 중 기업이 모두 탈락하던 것
)


@pytest.mark.parametrize(
    ("op", "value", "text", "expected"),
    [
        ("not_in", SC, CASE_128365, ("in", SC)),
        ("neq", "closed", "폐업한 기업은 지원 제외", ("in", ["closed"])),
        ("not_in", ["operating"], "휴·폐업 기업 제외", ("not_in", ["operating"])),  # 이미 맞음
        ("in", SC, "휴·폐업 기업 제외", ("in", SC)),
        ("eq", "suspended", "휴업 중인 기업은 지원 제외", ("eq", "suspended")),
        ("in", ["operating"], "현재 사업 운영 중인 자 제외", ("in", ["operating"])),  # 재기 지원
    ],
)
def test_inverted_business_status_exclusion(op, value, text, expected):
    rule, report = _norm_one(
        kind="exclusion", field="business_status", op=op, value=value, text=text
    )
    assert (rule["op"], rule["value"]) == expected
    assert bool(report.downgraded) == ((op, value) != expected)


def test_eligibility_business_status_is_not_touched():
    """'폐업한 소상공인' 대상 재기 지원 같은 자격 조건은 그대로 둔다."""
    rule, report = _norm_one(
        kind="eligibility", field="business_status", op="in", value=["closed"], text="폐업 소상공인"
    )
    assert (rule["op"], rule["value"], report.downgraded) == ("in", ["closed"], [])


@pytest.mark.parametrize(
    ("kind", "op", "value", "expected"),
    [
        ("exclusion", "eq", False, ("eq", True)),  # "체납 없으면 제외" → 체납 있으면 제외
        ("exclusion", "neq", True, ("eq", True)),
        ("exclusion", "eq", True, ("eq", True)),
        ("exclusion", "neq", False, ("neq", False)),  # 뜻이 같아 그대로
        ("eligibility", "eq", True, ("eq", False)),  # "체납 기업만 지원" → 체납 없어야 함
        ("eligibility", "eq", False, ("eq", False)),
    ],
)
def test_inverted_bad_flags(kind, op, value, expected):
    for key in ("tax_delinquent", "participation_restricted"):
        rule, _ = _norm_one(
            kind=kind, field="custom", custom_key=key, op=op, value=value, text="체납"
        )
        assert (rule["op"], rule["value"]) == expected


def test_prior_support_is_not_touched():
    """이전 수혜 기업만 대상인 후속 지원도 있으므로 prior_support는 고치지 않는다."""
    rule, _ = _norm_one(
        kind="eligibility",
        field="custom",
        custom_key="prior_support",
        op="eq",
        value=True,
        text="기존 수혜기업",
    )
    assert (rule["op"], rule["value"]) == ("eq", True)


def test_fixed_exclusion_judges_operating_company_as_met():
    """판정까지: 바로잡으면 영업 중 B사·예비창업 A사 모두 충족 (개업 전은 휴·폐업 아님)."""
    from tests.test_eligibility_engine import A_SA, B_SA, analysis, cond, judge

    rule, _ = _norm_one(
        kind="exclusion",
        field="business_status",
        op="not_in",
        value=["suspended", "closed"],
        text="접수 마감일 현재 휴업·폐업 중이면 신청 불가",
    )
    rule = {**rule, "id": "r30", "evidence": []}
    a = analysis(lambda raw: raw["eligibility_rules"]["root"]["items"].append(rule))
    assert cond(judge(B_SA, a), "r30").status == "met"
    assert cond(judge(A_SA, a), "r30").status == "met"
    assert cond(judge({**B_SA, "business_status": "closed"}, a), "r30").status == "unmet"
