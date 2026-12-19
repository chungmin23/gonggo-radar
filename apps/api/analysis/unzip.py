"""ZIP 안전 해제 (TRD 8-3, NFR-ANA-04, TC-ANA-09).

- 풀린 전체 200MB · 항목 50개 · 항목 하나 50MB를 넘으면 중단
  (헤더 크기를 믿지 않고 실제로 읽은 양으로 센다)
- 절대경로 · `..` 경로 · 심볼릭 링크가 하나라도 있으면 ZIP 전체를 거부
- 깊이 1단계: 안쪽 ZIP은 풀지 않고 건너뜀 (skipped)
- 디스크에 쓰지 않고 메모리에서만 다룬다 (파일 덮어쓰기 불가)
"""

from __future__ import annotations

import io
import stat
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from analysis.filetype import FileType, sniff

MAX_ENTRIES = 50
MAX_TOTAL_BYTES = 200 * 1024 * 1024
MAX_ENTRY_BYTES = 50 * 1024 * 1024
_CHUNK = 1024 * 1024
_UTF8_FLAG = 0x800


class UnsafeZip(Exception):
    """ZIP 전체를 거부한다. code: unsafe_path / too_many / too_large / bad_zip"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ZipEntry:
    name: str  # 경로를 뺀 파일명
    path: str  # ZIP 안 경로 (표시용)
    data: bytes
    filetype: FileType
    skipped_reason: str | None = None  # nested_zip / encrypted


def _decode_name(info: zipfile.ZipInfo) -> str:
    """한국 ZIP은 UTF-8 표시 없이 CP949로 이름을 담는 경우가 많다."""
    if info.flag_bits & _UTF8_FLAG:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def _check_path(name: str) -> None:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":"):
        raise UnsafeZip("unsafe_path", f"절대경로 항목: {name}")
    if ".." in PurePosixPath(normalized).parts:
        raise UnsafeZip("unsafe_path", f"상위 경로 항목: {name}")


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def safe_unzip(data: bytes) -> list[ZipEntry]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise UnsafeZip("bad_zip", "ZIP 파일을 열 수 없습니다.") from e

    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        # 먼저 전부 검사한 뒤에 푼다 (위험한 항목이 하나라도 있으면 아무것도 풀지 않음)
        for info in infos:
            _check_path(_decode_name(info))
            if _is_symlink(info):
                raise UnsafeZip("unsafe_path", f"심볼릭 링크 항목: {_decode_name(info)}")
        infos = [i for i in infos if not _is_junk(_decode_name(i))]
        if len(infos) > MAX_ENTRIES:
            raise UnsafeZip("too_many", f"항목이 {MAX_ENTRIES}개를 넘습니다 ({len(infos)}개).")

        entries: list[ZipEntry] = []
        total = 0
        for info in infos:
            path = _decode_name(info)
            name = PurePosixPath(path.replace("\\", "/")).name
            if info.flag_bits & 0x1:
                entries.append(ZipEntry(name, path, b"", "unknown", "encrypted"))
                continue
            buf = bytearray()
            try:
                with zf.open(info) as fp:
                    while chunk := fp.read(_CHUNK):
                        buf += chunk
                        total += len(chunk)
                        if len(buf) > MAX_ENTRY_BYTES:
                            raise UnsafeZip("too_large", f"항목 하나가 50MB를 넘습니다: {name}")
                        if total > MAX_TOTAL_BYTES:
                            raise UnsafeZip("too_large", "풀린 전체 크기가 200MB를 넘습니다.")
            except (zipfile.BadZipFile, OSError, EOFError) as e:
                raise UnsafeZip("bad_zip", f"항목을 읽을 수 없습니다: {name}") from e
            content = bytes(buf)
            kind = sniff(content)
            skipped = "nested_zip" if kind == "zip" else None
            entries.append(ZipEntry(name, path, b"" if skipped else content, kind, skipped))
        return entries


def _is_junk(path: str) -> bool:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    return any(p == "__MACOSX" or p.startswith("._") for p in parts) or parts[-1] in (
        ".DS_Store",
        "Thumbs.db",
    )
