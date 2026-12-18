"""첨부 형식 판별과 ZIP 안전 해제 (FR-ANA-03, NFR-ANA-04, TC-ANA-09)."""

import io
import stat
import zipfile
from pathlib import Path

import pytest

from analysis import unzip
from analysis.filetype import sniff
from analysis.unzip import UnsafeZip, safe_unzip

ATTACHMENTS = Path(__file__).parent / "fixtures" / "attachments"


def _zip(entries: dict[str, bytes], *, symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
    return buf.getvalue()


def _cp949_zip(name: str, data: bytes) -> bytes:
    """한국 압축 프로그램처럼 UTF-8 표시 없이 CP949 바이트로 이름을 담은 ZIP.

    zipfile은 ASCII가 아닌 이름에 UTF-8 표시를 붙이므로,
    같은 길이의 ASCII 이름으로 쓴 뒤 바이트를 바꾼다.
    """
    raw = name.encode("cp949")
    placeholder = "X" * len(raw)
    blob = _zip({placeholder: data})
    assert blob.count(placeholder.encode()) == 2  # 로컬 헤더 + 중앙 디렉터리
    return blob.replace(placeholder.encode(), raw)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("PBLN_000000000128463_hwpx.hwpx", "hwpx"),
        ("PBLN_000000000128082_hwp.hwp", "hwp"),
        ("PBLN_000000000128462_pdf.pdf", "pdf"),
    ],
)
def test_sniff_real_attachments(name, expected):
    assert sniff((ATTACHMENTS / name).read_bytes()) == expected


def test_sniff_by_signature_not_extension():
    assert sniff(_zip({"a.txt": b"x"})) == "zip"
    assert sniff(_zip({"[Content_Types].xml": b"<x/>", "xl/workbook.xml": b"<x/>"})) == "xlsx"
    assert sniff(b"<html>not a pdf</html>") == "unknown"
    # OLE지만 HWP가 아닌 파일 (예: 옛 .doc)
    assert sniff(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 100) == "unknown"


def test_unzip_extracts_and_detects_types():
    pdf = (ATTACHMENTS / "PBLN_000000000128462_pdf.pdf").read_bytes()
    entries = safe_unzip(_zip({"서식/붙임1.pdf": pdf, "readme.txt": b"hello"}))
    by_name = {e.name: e for e in entries}
    assert by_name["붙임1.pdf"].filetype == "pdf"
    assert by_name["붙임1.pdf"].data == pdf
    assert by_name["붙임1.pdf"].path == "서식/붙임1.pdf"
    assert by_name["readme.txt"].filetype == "unknown"


def test_unzip_decodes_cp949_names():
    entries = safe_unzip(_cp949_zip("사업계획서_양식.hwp", b"x"))
    assert entries[0].name == "사업계획서_양식.hwp"


def test_unzip_skips_junk_and_nested_zip():
    inner = _zip({"a.txt": b"a"})
    entries = safe_unzip(_zip({"__MACOSX/._a": b"x", ".DS_Store": b"x", "inner.zip": inner}))
    assert [(e.name, e.skipped_reason) for e in entries] == [("inner.zip", "nested_zip")]
    assert entries[0].data == b""


@pytest.mark.parametrize("bad", ["../../etc/passwd", "/abs/path.txt", "a/../../b.txt", "C:/x.txt"])
def test_unzip_rejects_unsafe_paths(bad):
    with pytest.raises(UnsafeZip) as e:
        safe_unzip(_zip({"ok.txt": b"ok", bad: b"x"}))
    assert e.value.code == "unsafe_path"


def test_unzip_rejects_symlink():
    with pytest.raises(UnsafeZip) as e:
        safe_unzip(_zip({"ok.txt": b"ok"}, symlink="link"))
    assert e.value.code == "unsafe_path"


def test_unzip_rejects_too_many_entries():
    with pytest.raises(UnsafeZip) as e:
        safe_unzip(_zip({f"f{i}.txt": b"x" for i in range(unzip.MAX_ENTRIES + 1)}))
    assert e.value.code == "too_many"


def test_unzip_stops_zip_bomb_by_bytes_read(monkeypatch):
    """TC-ANA-09: 압축은 작지만 풀면 큰 ZIP. 헤더 크기가 아니라 읽은 양으로 멈춘다."""
    monkeypatch.setattr(unzip, "MAX_TOTAL_BYTES", 3 * 1024 * 1024)
    bomb = _zip({f"zeros{i}.bin": b"\0" * (2 * 1024 * 1024) for i in range(3)})
    assert len(bomb) < 100_000
    with pytest.raises(UnsafeZip) as e:
        safe_unzip(bomb)
    assert e.value.code == "too_large"


def test_unzip_stops_single_entry_over_50mb():
    bomb = _zip({"zeros.bin": b"\0" * (unzip.MAX_ENTRY_BYTES + 1)})
    with pytest.raises(UnsafeZip) as e:
        safe_unzip(bomb)
    assert e.value.code == "too_large"


def test_unzip_rejects_garbage():
    with pytest.raises(UnsafeZip) as e:
        safe_unzip(b"PK\x03\x04 not really a zip")
    assert e.value.code == "bad_zip"
