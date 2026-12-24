"""API 서버 설정 (TRD 6-1, PLAN 1-2).

필수 6개는 환경변수 또는 apps/api/.env 에서 읽는다. 선택 설정은 코드 기본값을 두고
같은 이름의 환경변수가 있으면 덮어쓴다.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=API_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # 필수 (PLAN 1-2)
    # 공공데이터포털 Decoding 키. 없으면 기존 .env 호환으로 SERVICE_KEY를 읽는다
    DATA_GO_KR_KEY: str = Field(validation_alias=AliasChoices("DATA_GO_KR_KEY", "SERVICE_KEY"))
    OPENAI_API_KEY: str
    SUPABASE_URL: str
    SUPABASE_SERVICE_ROLE_KEY: str
    ADMIN_SECRET: str
    WEB_ORIGIN: str  # 쉼표로 여러 개

    # 선택 (TRD 6-1). 등급 이름이므로 고정 모델 ID 확인 후 교체
    LLM_SMALL: str = "gpt-6-luna"
    LLM_MAIN: str = "gpt-6-luna"
    LLM_EVAL: str = "gpt-6-sol"
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    # LLM 호출 1회 상한 (TRD 7장). 기본값(600초 × 재시도 2)이면 걸린 호출이 큐를 10분 넘게 막는다
    LLM_TIMEOUT_SECONDS: float = 90
    LLM_MAX_RETRIES: int = 1
    # 근거 답변(FR-SRC-12)의 답 쓰기 시간 한도. 넘으면 검색 결과만 돌려준다
    SEARCH_ANSWER_TIMEOUT_SECONDS: float = 20
    # AI가 고른 분야로 거르지 않고 맞는 공고에 가산점만 준다. false면 예전처럼 분야로 거른다
    # (근거: eval/experiments-1225/08_분야필터_가산점.md)
    SEARCH_SOFT_CATEGORY: bool = True
    # 질문 해석 저장 (FR-SRC-10). 틀린 해석도 7일 굳어서 기본은 끈다 (eval/search-baseline.md)
    SEARCH_INTERPRET_CACHE: bool = False
    # 아래 둘은 실험용이라 기본은 끈다 (eval/experiments-1225/)
    # 짧은 단어 나열(3단어 이하)은 LLM 해석을 건너뛰고 원문 단어로만 검색
    SEARCH_SKIP_INTERPRET_SHORT: bool = False
    # 문장형 질문만 원문 단어 대신 해석 키워드를 기본으로 사용
    SEARCH_KEYWORD_BASE_BY_TYPE: bool = False

    # 로컬 시연·화면 확인용: true면 계획서 생성·평가에 가짜 LLM(plans/demo_llm.py)을 쓴다. 운영 금지
    PLAN_DEMO_LLM: bool = False

    # 선택: 로컬 Supabase가 비대칭 키(JWKS) 대신 HS256 레거시 비밀값으로 서명할 때만 넣는다.
    # 비어 있으면 JWKS(`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`)로만 검증한다.
    SUPABASE_JWT_SECRET: str | None = None

    @property
    def web_origins(self) -> list[str]:
        return [o.strip() for o in self.WEB_ORIGIN.split(",") if o.strip()]

    @property
    def jwks_url(self) -> str:
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"

    @property
    def jwt_issuer(self) -> str:
        return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # 값은 환경변수에서 채움
