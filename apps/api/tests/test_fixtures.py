"""가짜 데이터가 Schema v0와 맞는지 확인 (다른 담당이 이 파일로 먼저 개발)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.analysis_v1 import AnnouncementAnalysisRow, Rule, RuleGroup
from schemas.common import Evidence, FieldValue
from schemas.eligibility import EligibilityResponse

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _rule_ids(row: AnnouncementAnalysisRow) -> set[str]:
    assert row.eligibility_rules.root is not None
    ids: set[str] = set()
    for item in row.eligibility_rules.root.items:
        ids |= {r.id for r in item.rules} if isinstance(item, RuleGroup) else {item.id}
    return ids


def test_analysis_fixture_validates():
    row = AnnouncementAnalysisRow.model_validate(_load("analysis-example-128244.json"))
    root = row.eligibility_rules.root
    assert root is not None and root.op == "AND"
    group = root.items[0]
    assert isinstance(group, RuleGroup) and group.op == "OR"
    rules = {r.id: r for r in root.items if isinstance(r, Rule)}
    assert rules["r3"].remediable and rules["r3"].remediation is not None
    assert rules["r4"].kind == "exclusion" and rules["r4"].custom_key == "tax_delinquent"
    assert rules["r5"].qualitative
    assert len(row.template_sections.variants) == 2


def test_eligibility_fixture_validates():
    res = EligibilityResponse.model_validate(_load("eligibility-example.json"))
    assert res.overall == "unknown"
    assert res.template_variant is not None


def test_eligibility_fixture_matches_analysis_rules():
    analysis = AnnouncementAnalysisRow.model_validate(_load("analysis-example-128244.json"))
    res = EligibilityResponse.model_validate(_load("eligibility-example.json"))
    assert {c.rule_id for c in res.conditions} == _rule_ids(analysis)


def test_found_requires_evidence():
    with pytest.raises(ValidationError):
        FieldValue[str].model_validate({"status": "found", "value": "x", "evidence": []})
    assert FieldValue[str].model_validate({"status": "not_found"}).value is None
    Evidence.model_validate({"file_id": 1, "page": 3, "quote": "q"})


def test_unknown_key_rejected():
    data = _load("eligibility-example.json")
    data["unexpected"] = 1
    with pytest.raises(ValidationError):
        EligibilityResponse.model_validate(data)


@pytest.mark.parametrize(
    ("name", "path", "id_key"),
    [
        ("bizinfo-response.json", ("response", "body", "items", "item"), "pblancId"),
        ("kstartup-response.json", ("data",), "pbanc_sn"),
    ],
)
def test_source_fixtures_shape(name, path, id_key):
    """실제 응답 1페이지 (FR-COL-01). 다시 받으면 공고가 바뀌므로 건수·id 형식만 본다."""
    items = _load(name)
    for key in path:
        items = items[key]
    assert 1 <= len(items) <= 100
    assert all(it.get(id_key) for it in items)
    assert len({it[id_key] for it in items}) == len(items)


def test_source_fixtures_have_no_secrets():
    """커밋되는 실제 응답에 키·다운로드 토큰·문의처 원문이 없어야 한다."""
    import re

    sources = (("bizinfo-response.json", "refrncNm"), ("kstartup-response.json", "prch_cnpl_no"))
    for name, contact in sources:
        text = (FIXTURES / name).read_text(encoding="utf-8")
        assert "serviceKey" not in text
        assert not re.search(r"downloadToken=(?!REDACTED)", text)
        assert not re.search(r"(?<![\w/=])0\d{1,2}-\d{3,4}-\d{4}", text)
        data = json.loads(text)
        items = data["data"] if "data" in data else data["response"]["body"]["items"]["item"]
        assert all(it.get(contact) in (None, "", "[가림: 문의처]") for it in items)


# 파일 앞부분 시그니처: HWP는 OLE 복합 문서, HWPX는 ZIP
_MAGIC = {
    ".hwp": bytes.fromhex("D0CF11E0A1B11AE1"),
    ".hwpx": b"PK\x03\x04",
    ".pdf": b"%PDF",
}


@pytest.mark.parametrize("ext", sorted(_MAGIC))
def test_attachment_samples_present(ext):
    """파서 테스트용 첨부 샘플이 형식마다 2개 이상 있고 실제 그 형식인지 (FR-ANA-04·05)."""
    files = sorted((FIXTURES / "attachments").glob(f"*{ext}"))
    assert len(files) >= 2
    for f in files:
        assert f.read_bytes().startswith(_MAGIC[ext]), f.name
