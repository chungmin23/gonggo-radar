"""테스트 공통: 실제 비밀값 없이 앱을 불러오도록 가짜 환경변수를 넣는다."""

import os

TEST_ENV = {
    "DATA_GO_KR_KEY": "test-data-go-kr-key",
    "OPENAI_API_KEY": "sk-test",
    "SUPABASE_URL": "http://127.0.0.1:54321",
    "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
    "ADMIN_SECRET": "test-admin-secret",
    "WEB_ORIGIN": "http://localhost:3000",
    "SUPABASE_JWT_SECRET": "test-jwt-secret-at-least-32-bytes-long!!",
}
# 로컬 .env 보다 우선하도록 덮어쓴다 (앱 import 전에 실행됨)
os.environ.update(TEST_ENV)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
