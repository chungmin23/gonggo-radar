"""파서 자식 프로세스 진입점: stdin의 파일을 파싱해 stdout에 JSON 1개를 쓴다.

{"ok": true, "lines": [...]} 또는 {"ok": false, "code": "scanned" | "error", "message": "..."}
"""

from __future__ import annotations

import json
import sys

MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024  # 1GB


def _limit_memory() -> None:
    """Linux(운영)에서는 주소 공간을 제한한다. macOS는 지원하지 않아 건너뛴다."""
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    except (ImportError, ValueError, OSError):
        pass


def main() -> None:
    filetype = sys.argv[1]
    data = sys.stdin.buffer.read()
    _limit_memory()
    try:
        if filetype == "hwpx":
            from analysis.parsers import hwpx as parser
        elif filetype == "hwp":
            from analysis.parsers import hwp as parser
        elif filetype == "pdf":
            from analysis.parsers import pdf as parser
        else:
            raise ValueError(filetype)
        result = {"ok": True, "lines": parser.parse(data)}
    except Exception as e:  # 어떤 실패든 JSON으로 알린다
        from analysis.parsers.pdf import ScannedPdf

        code = "scanned" if isinstance(e, ScannedPdf) else "error"
        result = {"ok": False, "code": code, "message": f"{type(e).__name__}: {e}"[:300]}
    # 부모는 UTF-8로 읽는다. Windows 기본 인코딩(cp949)으로 쓰면 일부 문자에서 죽는다
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
