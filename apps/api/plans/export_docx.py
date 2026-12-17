"""채택 버전 → DOCX (FR-PLN-24, API_SPEC 9-9). 요청 때 만들어 바로 돌려주고 저장하지 않는다.

평가 점수·미채택 버전·needs_info는 넣지 않는다 (TRD 5장 '내보내기 내용').
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date

from docx import Document
from docx.document import Document as DocumentType

AI_NOTICE = "AI 초안 · 제출 전 공고 지정 양식과 원문을 확인하세요"
DEFAULT_NOTICE = "기본 양식 · 공고 요구와 다를 수 있음"
NOT_WRITTEN = "(작성되지 않음)"

_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


@dataclass(frozen=True)
class ExportSection:
    title: str
    text: str | None  # 채택 버전 본문. 없으면 '(작성되지 않음)'
    budget: list[tuple[str, int]] | None = None  # 사업비 섹션: plan_info.budget (항목, 원)


@dataclass(frozen=True)
class ExportData:
    announcement_title: str
    company_name: str
    template_label: str
    default_template: bool
    created_on: date
    sections: list[ExportSection]


def build_docx(data: ExportData) -> bytes:
    doc = Document()
    doc.add_paragraph(AI_NOTICE)
    if data.default_template:
        doc.add_paragraph(DEFAULT_NOTICE)

    doc.add_heading("사업계획서", level=0)
    for label, value in [
        ("공고명", data.announcement_title),
        ("기업명", data.company_name),
        ("양식", data.template_label),
        ("생성일", data.created_on.isoformat()),
    ]:
        doc.add_paragraph(f"{label}: {value}")

    for section in data.sections:
        doc.add_heading(section.title, level=1)
        if not section.text:
            doc.add_paragraph(NOT_WRITTEN)
        else:
            # 사업비 섹션은 plan_info 기준 표를 따로 넣으므로 본문의 표는 뺀다
            _add_body(doc, section.text, keep_tables=section.budget is None)
        if section.budget:
            total = sum(amount for _, amount in section.budget)
            rows = [["항목", "금액"]]
            rows += [[item, _won(amount)] for item, amount in section.budget]
            rows.append(["합계", _won(total)])
            _add_table(doc, rows)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _won(amount: int) -> str:
    return f"{amount:,}원"


def _add_body(doc: DocumentType, text: str, *, keep_tables: bool) -> None:
    table: list[list[str]] = []
    for line in text.splitlines() + [""]:
        if _TABLE_ROW.match(line):
            if not _TABLE_RULE.match(line):
                table.append([c.strip() for c in line.strip().strip("|").split("|")])
            continue
        if table:
            if keep_tables:
                _add_table(doc, table)
            table = []
        if line.strip():
            doc.add_paragraph(line.strip())


def _add_table(doc: DocumentType, rows: list[list[str]]) -> None:
    width = max(len(r) for r in rows)
    t = doc.add_table(rows=len(rows), cols=width)
    t.style = "Table Grid"
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            t.cell(i, j).text = value
