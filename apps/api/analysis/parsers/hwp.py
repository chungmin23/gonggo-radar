"""HWP 5.0 파서 (FR-ANA-05). pyhwp(AGPL-3.0)의 XML 모델에서 문단과 표를 꺼낸다.

pyhwp의 텍스트 출력(hwp5txt)은 표를 `<표>` 한 줄로 바꿔 표 안 조건·배점을 잃는다 (실제 공고로 확인).
그래서 XML 모델(Paragraph → LineSeg → Text / TableControl → TableRow → TableCell → Paragraph)을
직접 순회한다.
"""

from __future__ import annotations

import io
import os
import tempfile

from lxml import etree

from analysis.parsers.blocks import Block, Para, Table, render

# 본문이 아닌 컨트롤: 머리말·꼬리말·쪽 번호·단 정의 등 (chid)
_SKIP_CHIDS = {"head", "foot", "pgnp", "cold", "secd", "atno", "nwno", "pghd"}


def parse(data: bytes) -> list[str]:
    from hwp5.xmlmodel import Hwp5File

    # olefile은 경로를 받는 쪽이 안정적이다. 파서는 별도 프로세스라 임시 파일은 그 안에서만 쓴다
    with tempfile.NamedTemporaryFile(suffix=".hwp", delete=False) as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        hwp = Hwp5File(path)
        try:
            buf = io.BytesIO()
            hwp.xmlevents(embedbin=False).dump(buf, xml_declaration=False)
        finally:
            hwp.close()
    finally:
        os.unlink(path)

    root = etree.fromstring(buf.getvalue(), parser=etree.XMLParser(huge_tree=True))
    body = root.find("BodyText")
    if body is None:
        return []
    blocks: list[Block] = []
    # 문단은 BodyText → SectionDef → ColumnSet 아래에 있다 (중간 단계는 버전마다 다를 수 있음)
    for p in _top_paragraphs(body):
        blocks.extend(_paragraph(p))
    return render(blocks)


def _paragraphs(parent: etree._Element) -> list[Block]:
    out: list[Block] = []
    for p in parent:
        if p.tag == "Paragraph":
            out.extend(_paragraph(p))
    return out


def _paragraph(p: etree._Element) -> list[Block]:
    blocks: list[Block] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            blocks.append(Para("".join(buf)))
            buf.clear()

    for seg in p:
        if seg.tag != "LineSeg":
            continue
        for el in seg:
            if el.tag == "Text":
                buf.append(el.text or "")
            elif el.tag == "Tab":
                buf.append(" ")
            elif el.tag == "ControlChar":
                if el.get("name") == "LINE_BREAK":
                    buf.append("\n")
            elif el.tag == "TableControl":
                flush()
                blocks.append(_table(el))
            elif el.get("chid") in _SKIP_CHIDS:
                continue
            else:
                # 글상자·도형 등 안의 문단 (그 안에 또 중첩된 문단은 _paragraph가 처리)
                inner = _top_paragraphs(el)
                if inner:
                    flush()
                    for q in inner:
                        blocks.extend(_paragraph(q))
    flush()
    return blocks or [Para("")]


def _top_paragraphs(el: etree._Element) -> list[etree._Element]:
    """el 아래 Paragraph 중 사이에 다른 Paragraph가 없는 것 (가장 바깥 단계)."""
    out = []
    for q in el.iter("Paragraph"):
        anc = q.getparent()
        while anc is not None and anc is not el and anc.tag != "Paragraph":
            anc = anc.getparent()
        if anc is el:
            out.append(q)
    return out


def _table(ctrl: etree._Element) -> Table:
    table = Table()
    body = ctrl.find("TableBody")
    if body is None:
        return table
    for tr in body.findall("TableRow"):
        row: list[list[Block]] = []
        for tc in tr.findall("TableCell"):
            row.append(_paragraphs(tc))
        table.rows.append(row)
    return table
