"""PDF 파서 (FR-ANA-04). pdfplumber로 페이지마다 글자를 뽑는다.

페이지 번호를 보존하려고 각 페이지 앞에 `[[page N]]` 줄을 넣는다. 근거 검증은 이 줄로
줄 번호 → 페이지를 계산한다 (DATA_MODEL 6-3: PDF는 line 대신 page).
글자가 거의 없으면 스캔본으로 보고 실패시킨다 (TRD 4-4 ②: failed(scanned)).
"""

from __future__ import annotations

import io
import re

from analysis.parsers.blocks import clean

PAGE_MARK = re.compile(r"^\[\[page (\d+)\]\]$")
MIN_TEXT_CHARS = 50  # 문서 전체에서 이보다 적으면 스캔본


class ScannedPdf(Exception):
    pass


def page_mark(n: int) -> str:
    return f"[[page {n}]]"


def parse(data: bytes) -> list[str]:
    import pdfplumber

    lines: list[str] = []
    chars = 0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            page_lines = [clean(line) for line in text.splitlines()]
            page_lines = [line for line in page_lines if line]
            chars += sum(len(line) for line in page_lines)
            lines.append(page_mark(i))
            lines.extend(page_lines)
            page.flush_cache()
    if chars < MIN_TEXT_CHARS:
        raise ScannedPdf("글자가 없는 PDF (스캔본)")
    return lines


def page_of_line(lines: list[str], line_no: int) -> int | None:
    """1부터 세는 줄 번호의 페이지. 페이지 표시가 없으면 None."""
    page = None
    for idx, line in enumerate(lines[:line_no], start=1):
        m = PAGE_MARK.match(line)
        if m:
            page = int(m.group(1))
        if idx == line_no:
            break
    return page
