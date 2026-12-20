"""첨부 파서 (FR-ANA-04·05, NFR-ANA-04, TC-ANA-07). 실제 기업마당 공고문으로 확인한다."""

import hashlib
from pathlib import Path

import pytest

from analysis.parsers import hwp, hwpx, pdf, run_parser
from analysis.parsers.blocks import Para, Table, clean, render
from analysis.pipeline import JobFailed, JobState, PipelineDeps, step_parse
from tests.analysis_fakes import FakeAnalysisRepo

ATTACHMENTS = Path(__file__).parent / "fixtures" / "attachments"


def _read(name: str) -> bytes:
    return (ATTACHMENTS / name).read_bytes()


# ---- 렌더링 규칙 ----


def test_render_table_rows_one_line_each():
    blocks = [
        Para("신청자격"),
        Table(
            rows=[[[Para("구분")], [Para("예비창업자")]], [[Para("소재지")], [Para("서울\n경기")]]]
        ),
        Para(""),
        Para(""),
        Para("끝"),
    ]
    assert render(blocks) == [
        "신청자격",
        "| 구분 | 예비창업자 |",
        "| 소재지 | 서울 경기 |",
        "",
        "끝",
    ]


def test_clean_removes_private_use_symbols_and_spaces():
    assert clean("\U000f02b2 지원\u3000 프로그램\t ") == "지원 프로그램"


# ---- 실제 공고문 ----


def test_hwp_keeps_table_contents():
    """hwp5txt는 표를 `<표>`로 바꿔 잃는다. 자격 조건 표가 살아 있어야 한다."""
    lines = hwp.parse(_read("PBLN_000000000127466_hwp.hwp"))
    assert "<표>" not in "\n".join(lines)
    assert any(line.startswith("| 정의 |") and "사업자등록증" in line for line in lines)
    assert "○ (지원금액) 개별 예비 창업자당 최대 10,000천원 이내" in lines
    assert sum(1 for line in lines if line.startswith("| ")) >= 30


def test_hwp_second_sample():
    lines = hwp.parse(_read("PBLN_000000000128082_hwp.hwp"))
    assert any("참가자격" in line for line in lines)
    assert any(line.startswith("| ") for line in lines)


def test_hwpx_keeps_tables_and_order():
    lines = hwpx.parse(_read("PBLN_000000000128463_hwpx.hwpx"))
    text = "\n".join(lines)
    assert "지정 제외 대상" in text
    assert sum(1 for line in lines if line.startswith("| ")) >= 50
    # 문서 순서 보존: 지정대상 안내가 제외 대상보다 먼저
    first = next(i for i, line in enumerate(lines) if "지정대상" in line)
    excl = next(i for i, line in enumerate(lines) if "지정 제외 대상" in line)
    assert first < excl


def test_pdf_marks_pages():
    lines = pdf.parse(_read("PBLN_000000000128462_pdf.pdf"))
    assert lines[0] == "[[page 1]]"
    assert "해양수산부 공고 제2026-1589호" in lines
    pages = [line for line in lines if pdf.PAGE_MARK.match(line)]
    assert len(pages) >= 2
    second = lines.index("[[page 2]]")
    assert pdf.page_of_line(lines, second + 2) == 2
    assert pdf.page_of_line(lines, 2) == 1


def _blank_pdf() -> bytes:
    """글자 없는 1쪽 PDF (스캔본 대용)."""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_scanned_pdf_is_detected():
    with pytest.raises(pdf.ScannedPdf):
        pdf.parse(_blank_pdf())


# ---- 별도 프로세스 ----


async def test_worker_process_parses_real_file():
    result = await run_parser("hwpx", _read("PBLN_000000000128461_hwpx.hwpx"))
    assert result.ok and len(result.lines) > 50


async def test_worker_reports_scanned_pdf():
    result = await run_parser("pdf", _blank_pdf())
    assert not result.ok and result.code == "scanned"


async def test_worker_survives_corrupt_file():
    """망가진 파일이어도 본 프로세스는 예외 없이 실패 결과만 받는다."""
    result = await run_parser("hwp", bytes.fromhex("D0CF11E0A1B11AE1") + b"garbage" * 100)
    assert not result.ok and result.code in ("error", "crashed")


async def test_worker_timeout_kills_process():
    result = await run_parser("pdf", _read("PBLN_000000000128455_pdf.pdf"), limit_seconds=0.05)
    assert not result.ok and result.code == "timeout"


# ---- 파이프라인 ② parse ----


def _deps(repo):
    return PipelineDeps(repo=repo, http=None, refetch=None)  # parse 단계는 HTTP를 쓰지 않음


def _stored(repo, ann_id, name, data, **kw):
    f = repo.add_file(ann_id, name, "u", file_hash=hashlib.sha256(data).hexdigest(), **kw)
    path = f"{ann_id}/{f['id']}/file.bin"
    repo.update_file(f["id"], {"storage_path": path})
    repo.storage[path] = data
    return f


async def test_parse_step_saves_lines_and_skips_non_documents():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    a = _stored(repo, 1, "공고문.hwp", _read("PBLN_000000000128082_hwp.hwp"))
    b = _stored(repo, 1, "신청서.xlsx", _xlsx())
    done = _stored(repo, 1, "이전.pdf", b"%PDF", parse_status="done", parsed_text="이전 결과")
    state = JobState(job_id=repo.add_job(1)["id"], announcement=repo.announcement(1))
    state.files = repo.files(1)
    await step_parse(state, _deps(repo))

    assert repo.file_rows[a["id"]]["parse_status"] == "done"
    assert "참가자격" in repo.file_rows[a["id"]]["parsed_text"]
    assert repo.file_rows[b["id"]]["parse_status"] == "skipped"
    assert repo.file_rows[done["id"]]["parsed_text"] == "이전 결과"  # 같은 파일은 다시 안 읽음
    assert all("parsed_text" in f for f in state.files)


async def test_parse_step_partial_failure_warns():
    """TC-ANA-07: 3개 중 1개 실패 → 나머지로 진행, warnings: file_failed."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    _stored(repo, 1, "공고문.hwpx", _read("PBLN_000000000128461_hwpx.hwpx"))
    _stored(repo, 1, "지침.pdf", _read("PBLN_000000000128462_pdf.pdf"))
    bad = _stored(repo, 1, "스캔.pdf", _blank_pdf())
    state = JobState(job_id=repo.add_job(1)["id"], announcement=repo.announcement(1))
    state.files = repo.files(1)
    await step_parse(state, _deps(repo))
    assert repo.file_rows[bad["id"]]["parse_status"] == "failed"
    assert [(w.code, w.file_ids) for w in state.warnings] == [("file_failed", [bad["id"]])]
    assert "스캔본" in state.warnings[0].message


async def test_parse_step_rewarns_file_that_failed_before():
    """다시 분석: 지난번에 읽지 못한 같은 파일도 file_failed 경고가 다시 남는다 (E2E 12/20 11차)."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    _stored(repo, 1, "공고문.hwpx", _read("PBLN_000000000128461_hwpx.hwpx"))
    poster = _stored(repo, 1, "포스터.pdf", _blank_pdf(), parse_status="failed")
    state = JobState(job_id=repo.add_job(1)["id"], announcement=repo.announcement(1))
    state.files = repo.files(1)
    await step_parse(state, _deps(repo))
    assert [(w.code, w.file_ids) for w in state.warnings] == [("file_failed", [poster["id"]])]
    assert "스캔본" in state.warnings[0].message


async def test_parse_step_does_not_rewarn_file_warned_in_this_job():
    """다운로드 실패처럼 이번 작업에서 이미 경고한 파일은 다시 읽거나 두 번 경고하지 않는다."""
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    _stored(repo, 1, "공고문.hwpx", _read("PBLN_000000000128461_hwpx.hwpx"))
    gone = _stored(repo, 1, "포스터.pdf", _blank_pdf(), parse_status="failed")
    state = JobState(job_id=repo.add_job(1)["id"], announcement=repo.announcement(1))
    state.warn("file_failed", "포스터.pdf 다운로드 실패 (404)", [gone["id"]])
    state.files = repo.files(1)
    await step_parse(state, _deps(repo))
    assert len(state.warnings) == 1 and "다운로드 실패" in state.warnings[0].message


async def test_parse_step_all_failed_fails_job():
    repo = FakeAnalysisRepo()
    repo.add_announcement(id=1)
    _stored(repo, 1, "스캔.pdf", _blank_pdf())
    state = JobState(job_id=repo.add_job(1)["id"], announcement=repo.announcement(1))
    state.files = repo.files(1)
    with pytest.raises(JobFailed) as e:
        await step_parse(state, _deps(repo))
    assert e.value.code == "parse_failed_all"


def _xlsx() -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<x/>")
        zf.writestr("xl/workbook.xml", "<x/>")
    return buf.getvalue()
