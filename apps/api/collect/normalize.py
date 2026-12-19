"""두 출처 응답 1건 → Announcement (FR-COL-02·03·06, API_SPEC 10-1·10-2).

- 날짜를 읽지 못하면 apply_start/apply_end는 None, 원문은 apply_period_text에 둔다.
- HTML 태그를 지우고 엔티티를 복원한다 (줄바꿈은 살림).
- 기업마당 첨부는 이름·URL이 '@'로 이어져 오므로 순서대로 짝지어 파일당 1개로 나눈다.
"""

import html
import re
from datetime import date
from typing import Any

from collect.mapping import category_std, region_from_hashtags, region_from_kstartup
from schemas.announcement import Announcement, AnnouncementFile

_DATE_RE = re.compile(r"(\d{4})[-./]?(\d{2})[-./]?(\d{2})")
_BLOCK_TAG_RE = re.compile(r"<\s*(br|/p|/div|/li|/tr|/h\d)\b[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_KSTARTUP_METHODS = (
    ("aply_mthd_onli_rcpt_istc", "온라인"),
    ("aply_mthd_eml_rcpt_istc", "이메일"),
    ("aply_mthd_vst_rcpt_istc", "방문"),
    ("aply_mthd_pssr_rcpt_istc", "우편"),
    ("aply_mthd_fax_rcpt_istc", "팩스"),
    ("aply_mthd_etc_istc", "기타"),
)


def _text(value: Any) -> str | None:
    """빈 문자열·공백·None → None, 그 밖에는 앞뒤 공백을 뺀 문자열."""
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def _url(*values: Any) -> str | None:
    """값들 중 http(s)로 시작하는 첫 주소. 'K-Startup 누리집' 같은 문장은 주소로 쓰지 않음."""
    for value in values:
        s = _text(value)
        if s and s.lower().startswith(("http://", "https://")):
            return s
    return None


def parse_date(value: str | None) -> date | None:
    """'2026-12-19', '20261219', '2026.12.19' → date. 그 밖은 None."""
    m = _DATE_RE.fullmatch((value or "").strip())
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def parse_period(text: str | None) -> tuple[date | None, date | None]:
    """'시작 ~ 끝' → 각각 날짜. '예산 소진시까지' 같은 문장은 (None, None)."""
    parts = (text or "").split("~")
    if len(parts) != 2:
        return None, None
    return parse_date(parts[0]), parse_date(parts[1])


def clean_html(value: str | None) -> str | None:
    """태그 제거 + 엔티티 복원 + 줄마다 공백 정리. 내용이 없으면 None."""
    if not value:
        return None
    s = _BLOCK_TAG_RE.sub("\n", value)
    s = _TAG_RE.sub("", s)
    s = html.unescape(s).replace("\xa0", " ").replace("\r", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in s.split("\n")]
    s = re.sub(r"\n{2,}", "\n", "\n".join(lines)).strip()
    return s or None


def split_files(kind: str, names: str | None, urls: str | None) -> list[AnnouncementFile]:
    """'a.hwp@b.pdf' + 'u1@u2' → 파일 2개 (이름·URL 순서대로). 이름이 빈 칸은 건너뜀."""
    name_list = (names or "").split("@")
    url_list = (urls or "").split("@")
    files: list[AnnouncementFile] = []
    for i, name in enumerate(name_list):
        name = name.strip()
        if not name:
            continue
        url = _text(url_list[i]) if i < len(url_list) else None
        files.append(AnnouncementFile(kind=kind, seq=len(files), name=name, source_url=url))
    return files


def normalize_bizinfo(item: dict[str, Any]) -> Announcement:
    period = _text(item.get("reqstBeginEndDe"))
    start, end = parse_period(period)
    category = _text(item.get("pldirSportRealmLclasCodeNm"))
    return Announcement(
        source="bizinfo",
        source_id=str(item["pblancId"]).strip(),
        title=str(item["pblancNm"]).strip(),
        organization=_text(item.get("excInsttNm")),
        ministry=_text(item.get("jrsdInsttNm")),
        category=category,
        category_std=category_std("bizinfo", category),
        target=_text(item.get("trgetNm")),
        region=region_from_hashtags(item.get("hashtags")),
        apply_start=start,
        apply_end=end,
        apply_period_text=period,
        summary=clean_html(item.get("bsnsSumryCn")),
        apply_method=clean_html(item.get("reqstMthPapersCn")),
        contact=_text(item.get("refrncNm")),
        detail_url=str(item["pblancUrl"]).strip(),
        apply_url=_url(item.get("rceptEngnHmpgUrl")),
        raw=item,
        files=split_files("notice", item.get("printFileNm"), item.get("printFlpthNm"))
        + split_files("file", item.get("fileNm"), item.get("flpthNm")),
    )


def normalize_kstartup(item: dict[str, Any]) -> Announcement:
    begin, end = _text(item.get("pbanc_rcpt_bgng_dt")), _text(item.get("pbanc_rcpt_end_dt"))
    period = f"{begin or ''} ~ {end or ''}" if (begin or end) else None
    methods = [
        f"{label}: {value}"
        for key, label in _KSTARTUP_METHODS
        if (value := clean_html(item.get(key)))
    ]
    category = _text(item.get("supt_biz_clsfc"))
    return Announcement(
        source="kstartup",
        source_id=str(item["pbanc_sn"]).strip(),
        title=str(item["biz_pbanc_nm"]).strip(),
        organization=_text(item.get("pbanc_ntrp_nm")),
        ministry=None,
        category=category,
        category_std=category_std("kstartup", category),
        target=_text(item.get("aply_trgt")),
        region=region_from_kstartup(item.get("supt_regin")),
        apply_start=parse_date(begin),
        apply_end=parse_date(end),
        apply_period_text=period,
        summary=clean_html(item.get("pbanc_ctnt")),
        apply_method="\n".join(methods) or None,
        contact=_text(item.get("prch_cnpl_no")),
        detail_url=str(item["detl_pg_url"]).strip(),
        apply_url=_url(item.get("aply_mthd_onli_rcpt_istc"), item.get("biz_aply_url")),
        raw=item,
    )
