"""수집 정규화 오프라인 테스트 (FR-COL-02·03·06, TC-COL-01·02). 외부 API 호출 없음."""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from collect.mapping import category_std, region_from_hashtags, region_from_kstartup
from collect.normalize import (
    clean_html,
    normalize_bizinfo,
    normalize_kstartup,
    parse_period,
    split_files,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _items(name: str) -> list[dict]:
    data = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return data["data"] if "data" in data else data["response"]["body"]["items"]["item"]


def _bizinfo_item(**over) -> dict:
    item = {
        "pblancId": "PBLN_000000000999001",
        "pblancNm": " 2027년 테스트 지원사업 공고 ",
        "jrsdInsttNm": "중소벤처기업부",
        "excInsttNm": "테스트진흥원",
        "pldirSportRealmLclasCodeNm": "기술",
        "trgetNm": "중소기업",
        "reqstBeginEndDe": "2026-12-19 ~ 2027-01-21",
        "bsnsSumryCn": "<p>개요</p>",
        "reqstMthPapersCn": "온라인 접수",
        "refrncNm": "테스트진흥원 기업지원팀",
        "hashtags": "기술,경남,창원,2027",
        "pblancUrl": "https://www.bizinfo.go.kr/view.do?pblancId=PBLN_000000000999001",
        "rceptEngnHmpgUrl": "",
        "printFileNm": "공고문.hwpx",
        "printFlpthNm": "https://example.com/n0",
        "fileNm": "",
        "flpthNm": "",
    }
    return item | over


def test_tc_col_01_unparsable_period_and_html_summary():
    """TC-COL-01: '예산 소진시까지' → 날짜 null + 원문 보존, HTML 제거, ministry·contact 채움."""
    item = _bizinfo_item(
        reqstBeginEndDe="예산 소진시까지",
        bsnsSumryCn=(
            "<p>서울 소재 <strong>AI</strong> 기업에&nbsp;최대 5,000만 원</p>"
            "<p><br></p><p style='x'>R&amp;D 연계 &lt;우대&gt;</p>"
        ),
    )
    a = normalize_bizinfo(item)
    assert (a.apply_start, a.apply_end) == (None, None)
    assert a.apply_period_text == "예산 소진시까지"
    assert a.summary == "서울 소재 AI 기업에 최대 5,000만 원\nR&D 연계 <우대>"
    assert a.ministry == "중소벤처기업부"
    assert a.contact == "테스트진흥원 기업지원팀"
    assert a.title == "2027년 테스트 지원사업 공고"
    assert a.apply_url is None  # 빈 문자열 → null


def test_tc_col_02_attachments_split_in_order():
    """TC-COL-02: fileNm='a.hwp@b.pdf', flpthNm='u1@u2' → 2행, 이름·URL 순서대로 짝."""
    a = normalize_bizinfo(_bizinfo_item(fileNm="a.hwp@b.pdf", flpthNm="u1@u2"))
    files = [f for f in a.files if f.kind == "file"]
    assert [(f.seq, f.name, f.source_url) for f in files] == [
        (0, "a.hwp", "u1"),
        (1, "b.pdf", "u2"),
    ]
    notices = [f for f in a.files if f.kind == "notice"]
    assert [(f.seq, f.name) for f in notices] == [(0, "공고문.hwpx")]


def test_split_files_tolerates_missing_urls_and_blanks():
    files = split_files("file", "a.hwp@@c.pdf", "u1")
    assert [(f.seq, f.name, f.source_url) for f in files] == [
        (0, "a.hwp", "u1"),
        (1, "c.pdf", None),
    ]
    assert split_files("file", "", "") == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-19 ~ 2027-01-21", (date(2026, 12, 19), date(2027, 1, 21))),
        ("20270105 ~ 20270126", (date(2027, 1, 5), date(2027, 1, 26))),
        ("상시 접수", (None, None)),
        ("2026-12-19 ~ 예산 소진시", (date(2026, 12, 19), None)),
        ("2026-02-30 ~ 2026-03-01", (None, date(2026, 3, 1))),
    ],
)
def test_parse_period(text, expected):
    assert parse_period(text) == expected


def test_clean_html_empty():
    assert clean_html("<p>&nbsp;</p>") is None
    assert clean_html(None) is None


def test_region_mapping_rules():
    """부록 B: 시도명만, 전남광주 분리, 정식 명칭 변환, 17개면 {전국}."""
    assert region_from_hashtags("기술,경남,창원") == ["경남"]
    assert region_from_hashtags("수출,전남광주,경상남도") == ["광주", "전남", "경남"]
    assert region_from_hashtags("창업,AI") is None
    all17 = "서울,부산,대구,인천,전남광주,대전,울산,세종,경기,강원,충북,충남,전북,경북,경남,제주"
    assert region_from_hashtags(all17) == ["전국"]
    assert region_from_kstartup("전국") == ["전국"]
    assert region_from_kstartup("서울") == ["서울"]
    assert region_from_kstartup("") is None


def test_category_mapping_unknown_is_etc():
    assert category_std("bizinfo", "기술") == "기술개발"
    assert category_std("kstartup", "시설ㆍ공간ㆍ보육") == "시설·공간"
    assert category_std("kstartup", "창업교육") == "경영·컨설팅·교육"  # 실제 응답 값
    assert category_std("kstartup", "융자ㆍ보증") == "자금"
    assert category_std("kstartup", "행사ㆍ네트워크") == "기타"
    assert category_std("kstartup", "없는 분야") == "기타"
    assert category_std("bizinfo", None) == "기타"


def test_kstartup_item_fields():
    item = {
        "pbanc_sn": 180011,
        "biz_pbanc_nm": "테스트 공고",
        "pbanc_ntrp_nm": "테스트기관",
        "supt_biz_clsfc": "인력",
        "aply_trgt": "일반기업",
        "pbanc_rcpt_bgng_dt": "20261211",
        "pbanc_rcpt_end_dt": "20270112",
        "pbanc_ctnt": "AI&middot;데이터 지원",
        "aply_mthd_onli_rcpt_istc": "K-Startup 누리집",
        "aply_mthd_eml_rcpt_istc": None,
        "biz_aply_url": "https://example.com/apply",
        "prch_cnpl_no": "[가림: 문의처]",
        "supt_regin": "전국",
        "detl_pg_url": "https://www.k-startup.go.kr/view?pbancSn=180011",
    }
    a = normalize_kstartup(item)
    assert a.source_id == "180011" and a.ministry is None
    assert (a.apply_start, a.apply_end) == (date(2026, 12, 11), date(2027, 1, 12))
    assert a.apply_period_text == "20261211 ~ 20270112"
    assert a.summary == "AI·데이터 지원"
    assert a.apply_method == "온라인: K-Startup 누리집"
    assert a.apply_url == "https://example.com/apply"  # 문장은 주소로 쓰지 않음
    assert a.category_std == "인력" and a.region == ["전국"] and a.files == []


@pytest.mark.parametrize(
    ("name", "normalize"),
    [("bizinfo-response.json", normalize_bizinfo), ("kstartup-response.json", normalize_kstartup)],
)
def test_real_fixtures_all_normalize(name, normalize):
    """실제 응답 100건이 모두 정규화되고, 날짜를 읽은 건은 시작 ≤ 마감 (FR-COL-02)."""
    items = _items(name)
    rows = [normalize(it) for it in items]
    assert len({r.source_id for r in rows}) == len(items)
    for r in rows:
        assert r.title and r.detail_url.startswith("http")
        # '<주요 변경사항>' 같은 본문 꺾쇠는 남고, HTML 태그는 없어야 함
        assert not re.search(r"</?(p|br|span|div|strong|b|font|table)\b", r.summary or "", re.I)
        if r.apply_start and r.apply_end:
            assert r.apply_start <= r.apply_end
        if r.apply_start is None and r.apply_end is None:
            assert r.apply_period_text  # 날짜를 못 읽으면 원문이 남아 있어야 함


def test_real_bizinfo_files_match_raw_counts():
    """실제 응답의 첨부 이름 수와 정규화된 파일 수가 같다 (FR-COL-03)."""
    for it in _items("bizinfo-response.json"):
        a = normalize_bizinfo(it)
        for kind, key in (("notice", "printFileNm"), ("file", "fileNm")):
            expected = [n for n in (it.get(key) or "").split("@") if n.strip()]
            got = [f.name for f in a.files if f.kind == kind]
            assert got == [n.strip() for n in expected]
