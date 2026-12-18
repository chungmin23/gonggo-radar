"""첨부 형식 판별 (TRD 8-3: 확장자가 아니라 파일 시그니처로).

HWPX·XLSX·DOCX는 모두 ZIP이라 안쪽 항목으로 다시 구분한다.
"""

from __future__ import annotations

import io
import zipfile
from typing import Literal

FileType = Literal["hwp", "hwpx", "pdf", "zip", "xlsx", "docx", "pptx", "image", "unknown"]

OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
ZIP_MAGIC = b"PK\x03\x04"
# HWP 5.0: OLE 복합 문서 안 FileHeader 스트림이 이 문자열로 시작한다
HWP5_SIGNATURE = b"HWP Document File"


def sniff(data: bytes) -> FileType:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(OLE_MAGIC):
        return "hwp" if HWP5_SIGNATURE in data else "unknown"
    if data.startswith(ZIP_MAGIC):
        return _sniff_zip(data)
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF8")):
        return "image"
    return "unknown"


def _sniff_zip(data: bytes) -> FileType:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            if "mimetype" in names:
                mimetype = zf.read("mimetype")[:64]
                if mimetype.startswith(b"application/hwp+zip"):
                    return "hwpx"
            if "[Content_Types].xml" in names:
                if any(n.startswith("xl/") for n in names):
                    return "xlsx"
                if any(n.startswith("word/") for n in names):
                    return "docx"
                if any(n.startswith("ppt/") for n in names):
                    return "pptx"
            # HWPX인데 mimetype이 빠진 경우
            if any(n.startswith("Contents/section") for n in names):
                return "hwpx"
    except (zipfile.BadZipFile, OSError, KeyError):
        return "unknown"
    return "zip"
