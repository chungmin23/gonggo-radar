"""HWPX 파서 (FR-ANA-04). 표준 라이브러리(zipfile + xml)만 쓴다 (TRD 3장).

구조: Contents/section{n}.xml → hp:p → hp:run → hp:t (글자)
                                       / hp:tbl → hp:tr → hp:tc → hp:subList → hp:p
"""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile

from analysis.parsers.blocks import Block, Para, Table, render

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_SECTION = re.compile(r"^Contents/section(\d+)\.xml$")
# 본문이 아닌 컨트롤 (머리말·꼬리말·쪽 번호 등)
_SKIP_CONTROLS = {"header", "footer", "pageNum", "pageNumCtrl", "pageHiding", "autoNum", "newNum"}


def parse(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        sections = sorted(
            (int(m.group(1)), name) for name in zf.namelist() if (m := _SECTION.match(name))
        )
        blocks: list[Block] = []
        for _, name in sections:
            root = ET.fromstring(zf.read(name))
            blocks.extend(_paragraphs(root))
    return render(blocks)


def _paragraphs(parent: ET.Element) -> list[Block]:
    out: list[Block] = []
    for p in parent.findall(f"{HP}p"):
        out.extend(_paragraph(p))
    return out


def _paragraph(p: ET.Element) -> list[Block]:
    """문단 하나. 안에 표가 있으면 표 앞 글자 / 표 / 표 뒤 글자 순서로 나눈다."""
    blocks: list[Block] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            blocks.append(Para("".join(buf)))
            buf.clear()

    for run in p.findall(f"{HP}run"):
        for el in run:
            tag = el.tag.removeprefix(HP)
            if tag == "t":
                buf.append(_text(el))
            elif tag == "tbl":
                flush()
                blocks.append(_table(el))
            elif tag in _SKIP_CONTROLS or tag == "secPr" or tag == "ctrl":
                continue
            else:
                # 글상자·도형 안 글자 (drawText → subList → p)
                for sub in el.iter(f"{HP}subList"):
                    flush()
                    blocks.extend(_paragraphs(sub))
    flush()
    return blocks or [Para("")]


def _text(t: ET.Element) -> str:
    parts = [t.text or ""]
    for child in t:
        tag = child.tag.removeprefix(HP)
        if tag == "lineBreak":
            parts.append("\n")
        elif tag in ("tab", "fwSpace", "hwSpace", "nbSpace"):
            parts.append(" ")
        parts.append(child.tail or "")
    return "".join(parts)


def _table(tbl: ET.Element) -> Table:
    table = Table()
    for tr in tbl.findall(f"{HP}tr"):
        row: list[list[Block]] = []
        for tc in tr.findall(f"{HP}tc"):
            sub = tc.find(f"{HP}subList")
            row.append(_paragraphs(sub) if sub is not None else [])
        table.rows.append(row)
    return table
