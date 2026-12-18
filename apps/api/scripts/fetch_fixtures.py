"""기업마당·K-Startup 실제 응답 1페이지(100건)를 받아 테스트 fixtures로 저장 (FR-COL-01).

사용법 (apps/api 에서):
    .venv/Scripts/python scripts/fetch_fixtures.py            # apps/api/.env 의 DATA_GO_KR_KEY
    .venv/Scripts/python scripts/fetch_fixtures.py --env-file ../../../work/.env

- 키는 실행할 때 환경변수 또는 .env 파일에서만 읽고, 화면·파일에 쓰지 않는다.
  (응답에 키가 섞여 나와도 `<KEY>`로 가린다)
- 저장소에 커밋되는 파일이므로 아래 값은 가려서 저장한다 (fixtures/README.md 참고).
  - 문의처 필드(`refrncNm`, `prch_cnpl_no`): 담당자 이름·전화가 들어 있어 통째로 가림
  - 모든 문자열의 전화번호·이메일: `[전화]`, `[이메일]`
  - 첨부 다운로드 주소의 `downloadToken` 값: `REDACTED` (실행마다 바뀌는 일회성 값)
- 외부 라이브러리 없이 표준 라이브러리만 쓴다 (설치 전에도 실행 가능).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent
FIXTURES = API_DIR / "tests" / "fixtures"

BIZINFO_URL = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"
KSTARTUP_URL = (
    "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02"
)

CONTACT_FIELDS = {"refrncNm", "prch_cnpl_no"}
CONTACT_MASK = "[가림: 문의처]"
# 구분자(-, ., 괄호, 공백)가 있는 번호만 가린다. URL 속 긴 숫자(BC0102030405 등)는 그대로 둔다
PHONE_RE = re.compile(
    r"(?<![\w/=])(?:0\d{1,2}[-.)\s]\s?\d{3,4}[-.\s]\d{4}|1\d{3}-\d{4})(?!\d)"
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
TOKEN_RE = re.compile(r"(downloadToken=)[^&@\"\s]+")


def read_key(env_file: Path) -> str:
    """DATA_GO_KR_KEY(없으면 SERVICE_KEY)를 환경변수 → .env 순서로 읽는다. 값은 출력하지 않는다."""
    for name in ("DATA_GO_KR_KEY", "SERVICE_KEY"):
        if os.environ.get(name, "").strip():
            return urllib.parse.unquote(os.environ[name].strip())
    if env_file.is_file():
        values: dict[str, str] = {}
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
        for name in ("DATA_GO_KR_KEY", "SERVICE_KEY"):
            if values.get(name):
                return urllib.parse.unquote(values[name])
    sys.exit(f"DATA_GO_KR_KEY가 환경변수와 {env_file.name}에 없습니다.")


def call(url: str, params: dict[str, str], key: str) -> tuple[int, str]:
    full = url + "?" + urllib.parse.urlencode({"serviceKey": key, **params})
    req = urllib.request.Request(full, headers={"User-Agent": "gonggo-radar-fixture/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            status, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read()
    text = body.decode("utf-8", "replace")
    for k in {key, urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key)}:
        text = text.replace(k, "<KEY>")
    return status, text


def scrub(value, field: str | None = None):
    """커밋해도 되는 값으로 바꾼다 (문의처 가림, 전화·이메일·다운로드 토큰 가림)."""
    if isinstance(value, dict):
        return {k: scrub(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, field) for v in value]
    if isinstance(value, str):
        if field in CONTACT_FIELDS and value.strip():
            return CONTACT_MASK
        value = TOKEN_RE.sub(r"\1REDACTED", value)
        value = EMAIL_RE.sub("[이메일]", value)
        return PHONE_RE.sub("[전화]", value)
    return value


def fetch(name: str, url: str, params: dict[str, str], key: str, items_path: tuple[str, ...]):
    status, text = call(url, params, key)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # 인증 오류 등은 XML로 온다. 키는 이미 가렸으므로 앞부분만 보여 준다
        sys.exit(f"[{name}] HTTP {status}, JSON 아님: {text[:300]}")
    items = data
    for k in items_path:
        items = items.get(k) if isinstance(items, dict) else None
    if not isinstance(items, list):
        sys.exit(f"[{name}] HTTP {status}, 응답에 {'.'.join(items_path)} 목록이 없음: {text[:300]}")
    out = FIXTURES / f"{name}-response.json"
    out.write_text(json.dumps(scrub(data), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[{name}] HTTP {status}, {len(items)}건 저장 → {out.relative_to(API_DIR)}")
    return data


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env-file", type=Path, default=API_DIR / ".env")
    args = ap.parse_args()
    key = read_key(args.env_file)

    biz = fetch(
        "bizinfo",
        BIZINFO_URL,
        {"dataType": "json", "pageNo": "1", "numOfRows": "100"},
        key,
        ("response", "body", "items", "item"),
    )
    body = biz["response"]["body"]
    print(f"  totalCount={body.get('totalCount')}")

    ks = fetch(
        "kstartup",
        KSTARTUP_URL,
        {"returnType": "json", "page": "1", "perPage": "100", "cond[rcrt_prgs_yn::EQ]": "Y"},
        key,
        ("data",),
    )
    print(f"  matchCount={ks.get('matchCount')}, totalCount={ks.get('totalCount')}")


if __name__ == "__main__":
    main()
