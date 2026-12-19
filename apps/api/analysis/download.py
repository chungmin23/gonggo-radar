"""첨부 다운로드 (FR-ANA-03·16, API_SPEC 10-6).

- 타임아웃 60초, 50MB를 넘으면 중단 (Content-Length를 믿지 않고 받은 양으로 센다)
- 기업마당 첨부 URL은 `downloadToken`이 있어야 하고, 없거나 만료되면 403이다.
  403·401·410 → DownloadExpired. 파이프라인이 그 공고만 기업마당 API(`pblancId` 단건 조회)로
  다시 받아 새 URL로 1회 재시도한다.
- 연결이 끊기는 등 일시 오류(전송 오류·5xx)는 1초 뒤 1회 다시 받는다 (E2E 12/19 E10:
  RemoteProtocolError로 HWPX가 빠진 채 분석됨). 시간 초과·4xx는 다시 받지 않는다.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import httpx

MAX_BYTES = 50 * 1024 * 1024
TIMEOUT_SECONDS = 60.0
BIZINFO_URL = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"
_EXPIRED_STATUS = (401, 403, 410)
RETRIES = 1  # 일시 오류 재시도 횟수
RETRY_BACKOFF_SECONDS = 1.0


class DownloadError(Exception):
    def __init__(self, message: str, *, expired: bool = False, transient: bool = False):
        super().__init__(message)
        self.expired = expired
        self.transient = transient  # 다시 받으면 될 수도 있는 오류 (연결 끊김·5xx)


@dataclass(frozen=True)
class SourceFile:
    """기업마당 응답 속 첨부 1개. (kind, seq)는 announcement_files와 같은 기준."""

    kind: str  # notice / file
    seq: int
    name: str
    url: str


async def fetch(client: httpx.AsyncClient, url: str) -> bytes:
    for attempt in range(RETRIES + 1):
        try:
            return await _fetch_once(client, url)
        except DownloadError as e:
            if not e.transient or attempt == RETRIES:
                raise
            await asyncio.sleep(RETRY_BACKOFF_SECONDS)
    raise AssertionError("unreachable")


async def _fetch_once(client: httpx.AsyncClient, url: str) -> bytes:
    try:
        async with client.stream("GET", url, timeout=TIMEOUT_SECONDS, follow_redirects=True) as r:
            if r.status_code in _EXPIRED_STATUS:
                raise DownloadError(f"HTTP {r.status_code}", expired=True)
            if r.status_code != 200:
                raise DownloadError(f"HTTP {r.status_code}", transient=r.status_code >= 500)
            declared = r.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                raise DownloadError("파일이 50MB를 넘습니다.")
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf += chunk
                if len(buf) > MAX_BYTES:
                    raise DownloadError("파일이 50MB를 넘습니다.")
            return bytes(buf)
    except httpx.TimeoutException as e:
        raise DownloadError("다운로드 시간 초과 (60초)") from e
    except httpx.TransportError as e:  # 연결 끊김·응답 깨짐 등
        raise DownloadError(f"다운로드 실패: {type(e).__name__}", transient=True) from e
    except httpx.HTTPError as e:
        raise DownloadError(f"다운로드 실패: {type(e).__name__}") from e


def files_from_bizinfo_item(item: dict) -> list[SourceFile]:
    """기업마당 응답 1건의 첨부 목록 (API_SPEC 10-1: 이름·URL을 `@`로 구분)."""
    out: list[SourceFile] = []
    for kind, name_key, url_key in (
        ("notice", "printFileNm", "printFlpthNm"),
        ("file", "fileNm", "flpthNm"),
    ):
        names = [n for n in (item.get(name_key) or "").split("@") if n]
        urls = [u for u in (item.get(url_key) or "").split("@") if u]
        for seq, (name, url) in enumerate(zip(names, urls, strict=False)):
            out.append(SourceFile(kind=kind, seq=seq, name=name, url=url))
    return out


async def refetch_bizinfo_files(
    client: httpx.AsyncClient, service_key: str, source_id: str
) -> list[SourceFile]:
    """공고 1건만 다시 조회해 새 다운로드 URL을 받는다 (`pblancId` 단건 조회, 2026-12-18 확인)."""
    params = {"serviceKey": service_key, "dataType": "json", "pblancId": source_id}
    try:
        r = await client.get(BIZINFO_URL, params=params, timeout=30.0)
        r.raise_for_status()
        items = r.json()["response"]["body"]["items"]["item"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        raise DownloadError(f"기업마당 재조회 실패: {type(e).__name__}", expired=True) from e
    if isinstance(items, dict):
        items = [items]
    for item in items or []:
        if item.get("pblancId") == source_id:
            return files_from_bizinfo_item(item)
    raise DownloadError("기업마당 재조회 결과에 공고가 없습니다.", expired=True)
