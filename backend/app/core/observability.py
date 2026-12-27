import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from opentelemetry import trace
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.telemetry import (
    TelemetryRegistry,
    collect_live_metrics_text,
    normalize_metric_path,
)
from app.db.session import get_db_session

MetricsRegistry = TelemetryRegistry


class ObservabilityMiddleware:
    """Pure ASGI middleware collecting Prometheus metrics and optional OTel spans."""

    def __init__(self, app: ASGIApp, settings: Settings, registry: MetricsRegistry) -> None:
        self.app = app
        self.settings = settings
        self.registry = registry
        self._tracer = trace.get_tracer("ai-admin-agent")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET"))
        path = str(scope.get("path", "/"))
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 200))
            await send(message)

        if self.settings.otel_enabled:
            norm_path = normalize_metric_path(path)
            with self._tracer.start_as_current_span(f"{method} {norm_path}") as span:
                span.set_attribute("http.method", method)
                span.set_attribute("http.route", norm_path)
                try:
                    await self.app(scope, receive, send_wrapper)
                finally:
                    span.set_attribute("http.status_code", status_code)
                    self.registry.record_http(
                        method, path, status_code, time.perf_counter() - start
                    )
        else:
            try:
                await self.app(scope, receive, send_wrapper)
            finally:
                self.registry.record_http(method, path, status_code, time.perf_counter() - start)


metrics_router = APIRouter(tags=["observability"])


@metrics_router.get("/metrics", response_class=PlainTextResponse)
async def get_prometheus_metrics(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> PlainTextResponse:
    """Expose Prometheus-formatted operational metrics under /api/v1/metrics."""
    registry: MetricsRegistry = request.app.state.metrics
    body = await collect_live_metrics_text(registry, db)
    return PlainTextResponse(
        content=body,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
