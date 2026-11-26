import re
import threading
import time
from collections import defaultdict

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse
from opentelemetry import trace
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings

_UUID_SEGMENT = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)"
)


def _normalize_path(path: str) -> str:
    return _UUID_SEGMENT.sub("/{id}", path)


class MetricsRegistry:
    """In-process Prometheus-compatible telemetry registry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._llm_requests: dict[tuple[str, str], int] = defaultdict(int)
        self._approval_decisions: dict[tuple[str, str], int] = defaultdict(int)

    def record_http(
        self, method: str, path: str, status_code: int, duration_seconds: float
    ) -> None:
        norm = _normalize_path(path)
        with self._lock:
            self._http_requests[(method, norm, status_code)] += 1
            self._http_duration_sum[(method, norm)] += max(0.0, duration_seconds)
            self._http_duration_count[(method, norm)] += 1

    def record_llm(self, provider: str, status: str) -> None:
        with self._lock:
            self._llm_requests[(provider, status)] += 1

    def record_approval(self, domain: str, decision: str) -> None:
        with self._lock:
            self._approval_decisions[(domain, decision)] += 1

    def render_prometheus_text(self) -> str:
        """Render counters and latency sums in Prometheus exposition format."""
        lines: list[str] = [
            "# HELP ai_admin_http_requests_total Total HTTP requests processed.",
            "# TYPE ai_admin_http_requests_total counter",
        ]
        with self._lock:
            for (method, path, status_code), count in sorted(self._http_requests.items()):
                lines.append(
                    f'ai_admin_http_requests_total{{method="{method}",path="{path}",'
                    f'status="{status_code}"}} {count}'
                )
            lines.extend(
                [
                    "# HELP ai_admin_http_request_duration_seconds_sum Cumulative HTTP latency.",
                    "# TYPE ai_admin_http_request_duration_seconds_sum counter",
                ]
            )
            for (method, path), total_dur in sorted(self._http_duration_sum.items()):
                lines.append(
                    f'ai_admin_http_request_duration_seconds_sum{{method="{method}",'
                    f'path="{path}"}} {total_dur:.6f}'
                )
            lines.extend(
                [
                    "# HELP ai_admin_http_request_duration_seconds_count HTTP timed request count.",
                    "# TYPE ai_admin_http_request_duration_seconds_count counter",
                ]
            )
            for (method, path), count in sorted(self._http_duration_count.items()):
                lines.append(
                    f'ai_admin_http_request_duration_seconds_count{{method="{method}",'
                    f'path="{path}"}} {count}'
                )
            lines.extend(
                [
                    "# HELP ai_admin_llm_requests_total LLM provider invocations by outcome.",
                    "# TYPE ai_admin_llm_requests_total counter",
                ]
            )
            for (provider, status), count in sorted(self._llm_requests.items()):
                lines.append(
                    f'ai_admin_llm_requests_total{{provider="{provider}",'
                    f'status="{status}"}} {count}'
                )
            lines.extend(
                [
                    "# HELP ai_admin_approval_decisions_total HITL review decisions by domain.",
                    "# TYPE ai_admin_approval_decisions_total counter",
                ]
            )
            for (domain, decision), count in sorted(self._approval_decisions.items()):
                lines.append(
                    f'ai_admin_approval_decisions_total{{domain="{domain}",'
                    f'decision="{decision}"}} {count}'
                )

        return "\n".join(lines) + "\n"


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
            with self._tracer.start_as_current_span(f"{method} {_normalize_path(path)}") as span:
                span.set_attribute("http.method", method)
                span.set_attribute("http.route", _normalize_path(path))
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
async def get_prometheus_metrics(request: Request) -> PlainTextResponse:
    """Expose Prometheus-formatted operational metrics."""
    registry: MetricsRegistry = request.app.state.metrics
    return PlainTextResponse(
        content=registry.render_prometheus_text(),
        media_type="text/plain; version=0.0.4",
    )
