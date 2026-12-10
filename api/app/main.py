from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.analysis import router as analysis
from app.chat import router as chat
from app.core import health
from app.core.config import get_settings
from app.core.db import migrate
from app.core.errors import ConfigError
from app.core.logging import configure_logging
from app.core.request_context import RequestContextMiddleware
from app.documents import router as documents
from app.retrieval import router as retrieval


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    migrate()
    yield


def create_app() -> FastAPI:
    configure_logging(get_settings().log_level)
    app = FastAPI(title="Job Portal API", version="0.1.0", lifespan=lifespan)
    origins = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestContextMiddleware)  # outermost: wraps CORS and the app

    @app.exception_handler(ConfigError)
    async def config_error_handler(_: Request, exc: ConfigError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(documents.jobs_router)
    app.include_router(retrieval.router)
    app.include_router(analysis.router)
    app.include_router(chat.router)
    return app


app = create_app()
