"""공고 레이더 API 서버 진입점.

실행: cd apps/api && uvicorn main:app --reload  (127.0.0.1:8000)
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from analysis.recovery import recover_on_startup as recover_analysis
from analysis.router import router as analysis_router
from eligibility.router import router as eligibility_router
from plans.router import router as plans_router
from plans.runner import recover_on_startup as recover_plans
from search.router import router as search_router
from shared.errors import install_error_handlers
from shared.settings import get_settings


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # 재시작으로 멈춘 작업 정리 (TRD 9장): running → failed, queued → 공용 큐에 다시
    await recover_analysis()
    await recover_plans()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="공고 레이더 API", version="0.1.0", lifespan=lifespan)

    # CORS: WEB_ORIGIN에 적힌 웹 주소만 허용 (TRD 8-2)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.web_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        # 웹이 DOCX 파일 이름(한글)을 읽도록 (API_SPEC 9-9)
        expose_headers=["Content-Disposition"],
    )
    install_error_handlers(app)

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    # 라우터는 각 담당이 기능 모듈에 만들고 여기서 등록한다
    # app.include_router(collect.router)      # /internal/collect (A)
    app.include_router(search_router)  # /v1/search, /v1/search/filters (A)
    app.include_router(analysis_router)  # /v1/announcements/{id}/analysis (B)
    app.include_router(eligibility_router)  # /v1/eligibility, /v1/companies/options (B)
    app.include_router(plans_router)  # /v1/plans (C)

    return app


app = create_app()
