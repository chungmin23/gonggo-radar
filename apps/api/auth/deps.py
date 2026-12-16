"""Supabase access token 검증 (API_SPEC 0-2, TRD 8-2).

- `Authorization: Bearer <access token>` 만 받는다. 사용자 id는 토큰 `sub`에서만 얻는다.
- 기본: JWKS(`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`)의 비대칭 키(ES256/RS256)로 검증.
  키는 PyJWKClient가 캐시한다 (모르는 kid가 오면 다시 받아 옴).
- 대안: 로컬 Supabase가 HS256 레거시 비밀값으로 서명하면 `SUPABASE_JWT_SECRET`을 넣는다.
  이 값이 있을 때만 HS256 토큰을 받는다 (없으면 HS256은 401).
- 없음·만료·위조·audience 불일치 → 401 UNAUTHORIZED (API_SPEC 0-3 형식).
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from shared.errors import unauthorized
from shared.settings import get_settings

AUDIENCE = "authenticated"
ASYMMETRIC_ALGS = ["ES256", "RS256"]
JWKS_CACHE_SECONDS = 600

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    is_anonymous: bool


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=JWKS_CACHE_SECONDS, timeout=5)


def verify_token(token: str) -> CurrentUser:
    settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg")
        if alg == "HS256":
            if not settings.SUPABASE_JWT_SECRET:
                raise unauthorized("지원하지 않는 토큰입니다.")
            key: object = settings.SUPABASE_JWT_SECRET
            algorithms = ["HS256"]
        elif alg in ASYMMETRIC_ALGS:
            key = _jwks_client(settings.jwks_url).get_signing_key_from_jwt(token).key
            algorithms = ASYMMETRIC_ALGS
        else:
            raise unauthorized("지원하지 않는 토큰입니다.")

        claims = jwt.decode(
            token,
            key,  # type: ignore[arg-type]
            algorithms=algorithms,
            audience=AUDIENCE,
            options={"require": ["exp", "sub", "aud"]},
        )
        return CurrentUser(id=UUID(claims["sub"]), is_anonymous=bool(claims.get("is_anonymous")))
    except jwt.ExpiredSignatureError as e:
        raise unauthorized("토큰이 만료되었습니다.") from e
    except (jwt.PyJWTError, ValueError, KeyError) as e:
        # PyJWKClientError(JWKS 조회 실패·kid 없음)도 PyJWTError 하위
        raise unauthorized("유효하지 않은 토큰입니다.") from e


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    """/v1/* 라우터의 의존성. sync 함수라 JWKS 조회는 스레드풀에서 실행된다."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise unauthorized()
    return verify_token(credentials.credentials)


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]
