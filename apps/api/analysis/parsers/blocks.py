"""파서 공통 형식: 문서 = 블록 목록 (문단 / 표). 렌더링하면 줄 단위 텍스트가 된다.

줄 번호가 근거 위치이므로 (FR-ANA-04) 렌더링 규칙은 형식과 상관없이 하나다.
- 문단 1개 = 1줄 (문단 안 줄바꿈은 줄을 나눔)
- 표 1행 = 1줄: `| 셀 | 셀 |`. 셀 안 여러 문단은 공백으로 잇는다. 셀 안 표도 같은 줄에 펼친다
- 빈 줄은 문단 구분으로 남기되 2개 이상 이어지면 1개로 줄인다
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# 한글 문서의 번호 기호 등은 사용자 정의 영역(PUA) 글자로 들어와 다른 곳에서 깨진다
_PUA = re.compile("[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")
_SPACES = re.compile(r"[ \t\u00a0\u3000\u2002-\u200b]+")


@dataclass
class Para:
    text: str


@dataclass
class Table:
    rows: list[list[list[Block]]] = field(default_factory=list)  # 행 → 셀 → 블록


Block = Para | Table


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", _PUA.sub("", text))
    return _SPACES.sub(" ", text).strip()


def _inline(blocks: list[Block]) -> str:
    parts: list[str] = []
    for b in blocks:
        if isinstance(b, Para):
            parts.extend(clean(line) for line in b.text.split("\n"))
        else:
            parts.extend(_row_line(row) for row in b.rows)
    return " ".join(p for p in parts if p)


def _row_line(row: list[list[Block]]) -> str:
    cells = [_inline(cell).replace("|", "¦") for cell in row]
    if not any(cells):
        return ""
    return "| " + " | ".join(cells) + " |"


def render(blocks: list[Block]) -> list[str]:
    lines: list[str] = []
    for b in blocks:
        if isinstance(b, Para):
            lines.extend(clean(line) for line in b.text.split("\n"))
        else:
            lines.extend(line for line in (_row_line(r) for r in b.rows) if line)
    # 빈 줄 연속을 1개로, 앞뒤 빈 줄 제거
    out: list[str] = []
    for line in lines:
        if not line and (not out or not out[-1]):
            continue
        out.append(line)
    while out and not out[-1]:
        out.pop()
    return out
