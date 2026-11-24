from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings, validate_production_security
from app.core.logging import configure_logging
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.db.session import DatabaseManager
from app.llm.router import LLMRouter


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application."""
    cfg = settings_override or get_settings()
    validate_production_security(cfg)
    configure_logging(cfg.log_level)

    db_manager = DatabaseManager(cfg)
    llm_router = LLMRouter(cfg)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        await app_instance.state.db.ensure_initialized()
        try:
            yield
        finally:
            await app_instance.state.db.dispose()

    application = FastAPI(
        title=cfg.app_name,
        version="0.1.0",
        description=(
            "Open-source, self-hosted AI administrative agent platform for executive "
            "scheduling, travel logistics, meeting briefing preparation, and "
            "correspondence triage."
        ),
        lifespan=lifespan,
    )
    application.state.settings = cfg
    application.state.db = db_manager
    application.state.llm_router = llm_router
    application.dependency_overrides[get_settings] = lambda: cfg

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(RateLimitMiddleware, settings=cfg)
    application.add_middleware(SecurityHeadersMiddleware, settings=cfg)
    application.include_router(api_v1_router, prefix=cfg.api_v1_prefix)
    return application


app = create_app()
