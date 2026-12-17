"""DOCX 내보내기 (FR-PLN-24, API_SPEC 9-9, TC-PLN-15)."""

import io
from datetime import date

from docx import Document

from plans.export_docx import AI_NOTICE, DEFAULT_NOTICE, ExportData, ExportSection, build_docx


def _data(**overrides) -> ExportData:
    base = {
        "announcement_title": "2027 AI 초기창업 지원사업",
        "company_name": "에이랩",
        "template_label": "서식모음.hwpx · 예비창업자용",
        "default_template": False,
        "created_on": date(2026, 12, 17),
        "sections": [
            ExportSection(title="문제 인식", text="첫 문단이다.\n\n둘째 문단이다."),
            ExportSection(
                title="실현 가능성",
                text="개발 계획이다.\n| 항목 | 금액 |\n|---|---|\n| 개발 | 3,000만 원 |",
                budget=[("개발", 30_000_000), ("마케팅", 20_000_000)],
            ),
            ExportSection(title="성장 전략", text=None),
            ExportSection(title="팀 구성", text="| 이름 | 역할 |\n|---|---|\n| 대표 | 개발 |"),
        ],
    }
    return ExportData(**{**base, **overrides})


def _doc(data: ExportData):
    return Document(io.BytesIO(build_docx(data)))


def _texts(doc) -> list[str]:
    return [p.text for p in doc.paragraphs]


def test_notice_cover_and_sections_in_order():
    doc = _doc(_data())
    texts = _texts(doc)
    assert texts[0] == AI_NOTICE
    assert DEFAULT_NOTICE not in texts
    assert any("2027 AI 초기창업 지원사업" in t for t in texts)
    assert any("에이랩" in t for t in texts)
    assert any("2026-12-17" in t for t in texts)
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 1"]
    assert headings == ["문제 인식", "실현 가능성", "성장 전략", "팀 구성"]
    assert "둘째 문단이다." in texts


def test_unwritten_section_is_marked():
    texts = _texts(_doc(_data()))
    i = texts.index("성장 전략")
    assert texts[i + 1] == "(작성되지 않음)"


def test_budget_table_from_plan_info_with_total_and_no_duplicate():
    doc = _doc(_data())
    tables = [[[c.text for c in r.cells] for r in t.rows] for t in doc.tables]
    budget = tables[0]
    assert budget[0] == ["항목", "금액"]
    assert budget[1:] == [
        ["개발", "30,000,000원"],
        ["마케팅", "20,000,000원"],
        ["합계", "50,000,000원"],
    ]
    assert not any("|" in t for t in _texts(doc))  # 본문의 마크다운 표는 그대로 남지 않음


def test_markdown_table_in_other_section_becomes_table():
    tables = _doc(_data()).tables
    assert [[c.text for c in r.cells] for r in tables[1].rows] == [
        ["이름", "역할"],
        ["대표", "개발"],
    ]


def test_default_template_adds_notice():
    texts = _texts(_doc(_data(default_template=True)))
    assert texts[:2] == [AI_NOTICE, DEFAULT_NOTICE]
