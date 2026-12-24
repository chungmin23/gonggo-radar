"""근거 묶음과 인용 확인 (FR-SRC-12). LLM·DB를 모르는 순수 함수만 둔다.

- build_doc: 글을 줄로 나누고 [문서번호:줄번호]를 붙인다.
- locate_quote: LLM이 인용한 문장이 그 문서에 정말 있는지 공백·기호를 빼고 찾는다.
공고 말고 다른 문서(예: 올린 공고문·제안요청서)에도 그대로 쓸 수 있다.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

BODY_LIMIT = 1500  # 문서 하나당 본문 글자 수
MIN_QUOTE = 4  # 이보다 짧은 인용(공백·기호 제외)은 어디에나 있어 근거로 보지 않는다
REF = re.compile(r"^\s*\[?\s*(\d+)\s*:\s*(\d+)\s*\]?\s*$")


@dataclass(frozen=True)
class EvidenceDoc:
    id: int
    lines: list[str]  # 1번 줄 = lines[0]
    truncated: bool = False

    def render(self) -> str:
        body = "\n".join(f"[{self.id}:{n}] {text}" for n, text in enumerate(self.lines, 1))
        note = "\n(본문이 길어 뒷부분을 잘랐음)" if self.truncated else ""
        return f'<공고 번호="{self.id}">\n{body}{note}\n</공고>'


def neutralize(text: str) -> str:
    """구분자(<공고>, <질문>)를 흉내 내거나 닫지 못하게 꺾쇠를 다른 글자로 바꾼다."""
    return text.replace("<", "‹").replace(">", "›")


def build_doc(
    doc_id: int, fields: list[tuple[str, str | None]], body: str, limit: int = BODY_LIMIT
) -> EvidenceDoc:
    """fields = (이름, 값) 머리 줄, body = 본문. 빈 값·빈 줄은 뺀다."""
    head = [f"{name}: {' '.join(value.split())}" for name, value in fields if value]
    body = body.strip()
    lines = head + [" ".join(line.split()) for line in body[:limit].splitlines()]
    return EvidenceDoc(doc_id, [neutralize(x) for x in lines if x], len(body) > limit)


def normalize(text: str) -> str:
    """글자와 숫자만 남긴다 (공백·기호·전각 차이 무시)."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def parse_ref(ref: str) -> tuple[int, int] | None:
    m = REF.match(ref)
    return (int(m[1]), int(m[2])) if m else None


def locate_quote(doc: EvidenceDoc, quote: str, hint: int | None = None) -> int | None:
    """인용이 시작하는 줄 번호. 없으면 None. 여러 줄에 걸친 인용도 찾는다.

    hint(LLM이 적은 줄)에 있으면 그 줄을, 아니면 처음 나온 줄을 돌려준다.
    """
    q = normalize(quote)
    if len(q) < MIN_QUOTE:
        return None
    lines = [normalize(x) for x in doc.lines]
    if hint and 1 <= hint <= len(lines) and q in lines[hint - 1]:
        return hint
    pos = "".join(lines).find(q)
    if pos < 0:
        return None
    for n, line in enumerate(lines, 1):
        if pos < len(line):
            return n
        pos -= len(line)
    return None
