from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.briefings.embeddings import EmbeddingService
from app.core.config import Settings, get_settings, validate_production_security
from app.core.logging import configure_logging
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.core.observability import MetricsRegistry, ObservabilityMiddleware
from app.core.telemetry import telemetry_router
from app.db.session import DatabaseManager
from app.integrations.registry import IntegrationRegistry
from app.jobs.scheduler import BackgroundJobScheduler
from app.llm.router import LLMRouter


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application."""
    cfg = settings_override or get_settings()
    validate_production_security(cfg)
    configure_logging(cfg.log_level)

    metrics = MetricsRegistry()
    db_manager = DatabaseManager(cfg)
    llm_router = LLMRouter(cfg, metrics=metrics)
    embedding_service = EmbeddingService(cfg)
    integrations = IntegrationRegistry(cfg)
    scheduler = BackgroundJobScheduler(
        settings=cfg,
        db=db_manager,
        llm_router=llm_router,
        embedding_service=embedding_service,
        integrations=integrations,
    )

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        await app_instance.state.db.ensure_initialized()
        await app_instance.state.scheduler.start()
        try:
            yield
        finally:
            await app_instance.state.scheduler.stop()
            await app_instance.state.db.dispose()

    application = FastAPI(
        title=cfg.app_name,
        version="1.1.0",
        description=(
            "Open-source, self-hosted AI administrative agent platform for executive "
            "scheduling, travel logistics, meeting briefing preparation, and "
            "correspondence triage."
        ),
        lifespan=lifespan,
    )
    application.state.settings = cfg
    application.state.metrics = metrics
    application.state.db = db_manager
    application.state.llm_router = llm_router
    application.state.embedding_service = embedding_service
    application.state.integrations = integrations
    application.state.scheduler = scheduler
    application.dependency_overrides[get_settings] = lambda: cfg

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.add_middleware(RateLimitMiddleware, settings=cfg)
    application.add_middleware(ObservabilityMiddleware, settings=cfg, registry=metrics)
    application.add_middleware(SecurityHeadersMiddleware, settings=cfg)
    application.include_router(telemetry_router)
    application.include_router(api_v1_router, prefix=cfg.api_v1_prefix)
    return application


app = create_app()
