"""파서 실행기: 형식별 파서를 별도 프로세스에서 파일당 60초 제한으로 실행한다 (TRD 8-3, NFR-ANA-04).

첨부는 신뢰하지 않는 입력이다. 파서가 멈추거나 메모리를 다 써도
API 서버 본 프로세스는 영향이 없어야 한다.
자식 프로세스: `python -m analysis.parsers.worker <type>` (stdin = 파일, stdout = JSON 결과).
"""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path

PARSE_TIMEOUT_SECONDS = 60
PARSEABLE = ("hwp", "hwpx", "pdf")
API_DIR = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ParseResult:
    ok: bool
    lines: list[str]
    code: str | None = None  # timeout / scanned / error / crashed
    message: str | None = None


async def run_parser(
    filetype: str, data: bytes, limit_seconds: float = PARSE_TIMEOUT_SECONDS
) -> ParseResult:
    if filetype not in PARSEABLE:
        raise ValueError(f"파서 없음: {filetype}")
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "analysis.parsers.worker",
        filetype,
        cwd=API_DIR,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(data), limit_seconds)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return ParseResult(False, [], "timeout", f"파싱 시간 초과 ({int(limit_seconds)}초)")
    if proc.returncode != 0:
        tail = err.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
        return ParseResult(False, [], "crashed", f"파서 비정상 종료: {tail[0][:200]}")
    try:
        result = json.loads(out)
    except ValueError:
        return ParseResult(False, [], "crashed", "파서 출력 형식 오류")
    return ParseResult(
        ok=result["ok"],
        lines=result.get("lines", []),
        code=result.get("code"),
        message=result.get("message"),
    )
