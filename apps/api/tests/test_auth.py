"""토큰 검증 (API_SPEC 0-2·0-3, TRD 8-2)."""

import time
import uuid

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth.deps import CurrentUserDep
from shared.errors import install_error_handlers
from tests.conftest import TEST_ENV

USER_ID = uuid.uuid4()


@pytest.fixture
def auth_client() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/v1/whoami")
    def whoami(user: CurrentUserDep) -> dict:
        return {"id": str(user.id), "is_anonymous": user.is_anonymous}

    return TestClient(app)


def _hs256(**overrides) -> str:
    claims = {
        "sub": str(USER_ID),
        "aud": "authenticated",
        "role": "authenticated",
        "is_anonymous": True,
        "exp": int(time.time()) + 600,
    }
    claims.update(overrides)
    return jwt.encode(claims, TEST_ENV["SUPABASE_JWT_SECRET"], algorithm="HS256")


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assert_401(res) -> None:
    assert res.status_code == 401
    body = res.json()
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert isinstance(body["error"]["message"], str)


def test_missing_token_401(auth_client):
    _assert_401(auth_client.get("/v1/whoami"))


def test_garbage_token_401(auth_client):
    _assert_401(auth_client.get("/v1/whoami", headers=_bearer("not-a-jwt")))


def test_unknown_kid_asymmetric_token_401(auth_client):
    # ES256 헤더인데 JWKS를 못 받거나 kid가 없음 → 401 (네트워크 실패도 401)
    fake = "eyJhbGciOiJFUzI1NiIsImtpZCI6Im5vcGUiLCJ0eXAiOiJKV1QifQ.e30.c2ln"
    _assert_401(auth_client.get("/v1/whoami", headers=_bearer(fake)))


def test_expired_token_401(auth_client):
    token = _hs256(exp=int(time.time()) - 10)
    _assert_401(auth_client.get("/v1/whoami", headers=_bearer(token)))


def test_wrong_audience_401(auth_client):
    _assert_401(auth_client.get("/v1/whoami", headers=_bearer(_hs256(aud="anon"))))


def test_wrong_secret_401(auth_client):
    token = jwt.encode(
        {"sub": str(USER_ID), "aud": "authenticated", "exp": int(time.time()) + 600},
        "another-secret-that-is-also-32-bytes-long",
        algorithm="HS256",
    )
    _assert_401(auth_client.get("/v1/whoami", headers=_bearer(token)))


def test_valid_hs256_token(auth_client):
    res = auth_client.get("/v1/whoami", headers=_bearer(_hs256()))
    assert res.status_code == 200
    assert res.json() == {"id": str(USER_ID), "is_anonymous": True}
