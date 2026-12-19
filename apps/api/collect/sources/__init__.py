"""실제 공공데이터 API 페이지 순회 (TRD 4-1 3-1, API_SPEC 10-1·10-2, FR-COL-01, NFR-COL-02).

- 기업마당: `pageNo`·`numOfRows=100`, 받은 건수가 `totalCount`에 닿으면 끝
- K-Startup: 모집 중(`cond[rcrt_prgs_yn::EQ]=Y`)만, `page`·`perPage=100`,
  `matchCount`에 닿으면 끝 (`totalCount` 아님)
- 요청당 타임아웃 30초. 5xx·429·연결 오류는 지수 백오프로 다시 시도해 최대 3번
  (TC-COL-07: 3회 연속 500 → 그 출처만 실패)
- 인증 오류는 JSON이 아닌 XML로 온다. 오류 메시지에 키가 섞이지 않게 가린다.
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from collections.abc import Callable, Iterator
from typing import Any

import httpx

log = logging.getLogger(__name__)

BIZINFO_URL = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"
KSTARTUP_URL = "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02"
PAGE_SIZE = 100
TIMEOUT_SECONDS = 30.0
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 1.0
_RETRY_STATUS = {429, 500, 502, 503, 504}
Sleep = Callable[[float], None] | None  # 테스트에서 대기 없이 돌리려고 바꿔 끼움


class SourceError(Exception):
    """다시 시도해도 안 되는 응답 (인증 오류, 형식 오류, 재시도 소진)."""


def _get_json(
    http: httpx.Client, url: str, params: dict[str, str], key: str, sleep: Sleep
) -> dict[str, Any]:
    last = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            r = http.get(url, params={"serviceKey": key, **params})
        except httpx.TransportError as e:
            last = f"{type(e).__name__}: {e}"
        else:
            if r.status_code not in _RETRY_STATUS:
                try:
                    return r.json()
                except ValueError:
                    raise SourceError(
                        f"HTTP {r.status_code}, JSON 아님: {_mask(r.text, key)[:200]}"
                    ) from None
            last = f"HTTP {r.status_code}"
        if attempt < MAX_ATTEMPTS:
            (sleep or time.sleep)(BACKOFF_SECONDS * 2 ** (attempt - 1))
    raise SourceError(f"{MAX_ATTEMPTS}회 시도 실패: {_mask(last, key)}")


def _mask(text: str, key: str) -> str:
    for k in {key, urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key)}:
        text = text.replace(k, "<KEY>")
    return text


def bizinfo_pages(
    http: httpx.Client,
    key: str,
    max_pages: int | None = None,
    sleep: Sleep = None,
) -> Iterator[dict[str, Any]]:
    got, page = 0, 1
    while max_pages is None or page <= max_pages:
        data = _get_json(
            http,
            BIZINFO_URL,
            {"dataType": "json", "pageNo": str(page), "numOfRows": str(PAGE_SIZE)},
            key,
            sleep,
        )
        header = data.get("response", {}).get("header", {})
        # 성공은 resultCode로만 판정 (resultMsg는 NORMAL_SERVICE)
        if header.get("resultCode") != "00":
            raise SourceError(f"resultCode={header.get('resultCode')} {header.get('resultMsg')}")
        body = data["response"]["body"]
        items = (body.get("items") or {}).get("item") or []
        if isinstance(items, dict):  # 1건이면 목록이 아니라 객체로 올 수 있다
            items = [items]
        yield from items
        got += len(items)
        if not items or got >= int(body.get("totalCount") or 0):
            return
        page += 1


def kstartup_pages(
    http: httpx.Client,
    key: str,
    max_pages: int | None = None,
    sleep: Sleep = None,
) -> Iterator[dict[str, Any]]:
    got, page = 0, 1
    while max_pages is None or page <= max_pages:
        params = {
            "returnType": "json",
            "page": str(page),
            "perPage": str(PAGE_SIZE),
            "cond[rcrt_prgs_yn::EQ]": "Y",
        }
        data = _get_json(http, KSTARTUP_URL, params, key, sleep)
        if "data" not in data:
            raise SourceError(f"응답에 data 목록이 없음: {str(data)[:200]}")
        items = data["data"] or []
        yield from items
        got += len(items)
        if not items or got >= int(data.get("matchCount") or 0):
            return
        page += 1


def live_fetchers(
    http: httpx.Client, key: str, max_pages: int | None = None
) -> dict[str, Callable[[], list[dict[str, Any]]]]:
    """run_collect에 넘기는 실제 API fetcher. 출처마다 따로 실패한다 (NFR-COL-03)."""
    key = urllib.parse.unquote(key)  # Encoding 키를 넣어도 동작하게. httpx가 다시 인코딩한다
    return {
        "bizinfo": lambda: list(bizinfo_pages(http, key, max_pages)),
        "kstartup": lambda: list(kstartup_pages(http, key, max_pages)),
    }


def new_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_SECONDS, headers={"User-Agent": "gonggo-radar-collect/0.1"})
