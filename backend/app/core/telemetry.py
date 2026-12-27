import re
import threading
from collections import defaultdict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApprovalRequest, InboxMessage, TravelItinerary
from app.db.session import get_db_session

_UUID_SEGMENT = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)"
)


def normalize_metric_path(path: str) -> str:
    """Collapse UUID path segments to keep Prometheus label cardinality bounded."""
    clean = path.split("?", 1)[0]
    return _UUID_SEGMENT.sub("/{id}", clean)


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class TelemetryRegistry:
    """Pure-stdlib, thread-safe Prometheus telemetry registry for AI Administrative Agent."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._llm_requests: dict[tuple[str, str], int] = defaultdict(int)
        self._approval_decisions: dict[tuple[str, str], int] = defaultdict(int)
        self._worker_runs: dict[tuple[str, str], int] = defaultdict(int)
        self._audit_chain_healthy: int = 1

    def record_http(
        self, method: str, path: str, status_code: int, duration_seconds: float
    ) -> None:
        """Record an HTTP request count and duration in seconds."""
        norm = normalize_metric_path(path)
        upper_method = method.upper()
        with self._lock:
            self._http_requests[(upper_method, norm, status_code)] += 1
            self._http_duration_sum[(upper_method, norm)] += max(0.0, duration_seconds)
            self._http_duration_count[(upper_method, norm)] += 1

    def record_llm(self, provider: str, status: str) -> None:
        """Record an LLM provider invocation outcome."""
        with self._lock:
            self._llm_requests[(provider, status)] += 1

    def record_approval(self, domain: str, decision: str) -> None:
        """Record a human-in-the-loop approval decision."""
        with self._lock:
            self._approval_decisions[(domain, decision)] += 1

    def record_worker_run(self, task_key: str, status: str) -> None:
        """Record a scheduled or manual Celery worker execution outcome."""
        with self._lock:
            self._worker_runs[(task_key, status)] += 1

    def set_audit_chain_healthy(self, healthy: bool) -> None:
        """Update the cached SHA-256 audit-chain integrity health gauge."""
        with self._lock:
            self._audit_chain_healthy = 1 if healthy else 0

    def render_prometheus_text(
        self,
        *,
        pending_approvals: int | None = None,
        approved_approvals: int | None = None,
        rejected_approvals: int | None = None,
        audit_chain_healthy: bool | None = None,
        audit_events_total: int | None = None,
        sla_breached_messages: int | None = None,
        active_disruptions: int | None = None,
    ) -> str:
        """Render operational counters and live gauges in Prometheus exposition text format."""
        with self._lock:
            http_requests = dict(self._http_requests)
            http_duration_sum = dict(self._http_duration_sum)
            http_duration_count = dict(self._http_duration_count)
            llm_requests = dict(self._llm_requests)
            approval_decisions = dict(self._approval_decisions)
            worker_runs = dict(self._worker_runs)
            cached_chain_healthy = self._audit_chain_healthy

        lines: list[str] = [
            "# HELP ai_admin_http_requests_total Total HTTP requests processed.",
            "# TYPE ai_admin_http_requests_total counter",
        ]
        for (method, path, status_code), count in sorted(http_requests.items()):
            lines.append(
                f'ai_admin_http_requests_total{{method="{_escape_label(method)}",'
                f'path="{_escape_label(path)}",status="{status_code}"}} {count}'
            )

        lines.extend(
            [
                "# HELP ai_admin_http_request_duration_seconds_sum Cumulative HTTP latency.",
                "# TYPE ai_admin_http_request_duration_seconds_sum counter",
            ]
        )
        for (method, path), total_dur in sorted(http_duration_sum.items()):
            lines.append(
                f'ai_admin_http_request_duration_seconds_sum{{method="{_escape_label(method)}",'
                f'path="{_escape_label(path)}"}} {total_dur:.6f}'
            )

        lines.extend(
            [
                "# HELP ai_admin_http_request_duration_seconds_count HTTP timed request count.",
                "# TYPE ai_admin_http_request_duration_seconds_count counter",
            ]
        )
        for (method, path), count in sorted(http_duration_count.items()):
            lines.append(
                f'ai_admin_http_request_duration_seconds_count{{method="{_escape_label(method)}",'
                f'path="{_escape_label(path)}"}} {count}'
            )

        lines.extend(
            [
                "# HELP ai_admin_llm_requests_total LLM provider invocations by outcome.",
                "# TYPE ai_admin_llm_requests_total counter",
            ]
        )
        for (provider, status), count in sorted(llm_requests.items()):
            lines.append(
                f'ai_admin_llm_requests_total{{provider="{_escape_label(provider)}",'
                f'status="{_escape_label(status)}"}} {count}'
            )

        lines.extend(
            [
                "# HELP ai_admin_approval_decisions_total HITL review decisions by domain.",
                "# TYPE ai_admin_approval_decisions_total counter",
            ]
        )
        for (domain, decision), count in sorted(approval_decisions.items()):
            lines.append(
                f'ai_admin_approval_decisions_total{{domain="{_escape_label(domain)}",'
                f'decision="{_escape_label(decision)}"}} {count}'
            )

        lines.extend(
            [
                "# HELP ai_admin_worker_runs_total Scheduled and manual worker executions.",
                "# TYPE ai_admin_worker_runs_total counter",
            ]
        )
        for (task_key, status), count in sorted(worker_runs.items()):
            lines.append(
                f'ai_admin_worker_runs_total{{task_key="{_escape_label(task_key)}",'
                f'status="{_escape_label(status)}"}} {count}'
            )

        if pending_approvals is not None:
            lines.extend(
                [
                    "# HELP ai_admin_hitl_approvals_pending Pending HITL approval requests.",
                    "# TYPE ai_admin_hitl_approvals_pending gauge",
                    f"ai_admin_hitl_approvals_pending {pending_approvals}",
                ]
            )

        if approved_approvals is not None:
            lines.extend(
                [
                    "# HELP ai_admin_hitl_approvals_approved_total "
                    "Approved and executed HITL requests.",
                    "# TYPE ai_admin_hitl_approvals_approved_total counter",
                    f"ai_admin_hitl_approvals_approved_total {approved_approvals}",
                ]
            )

        if rejected_approvals is not None:
            lines.extend(
                [
                    "# HELP ai_admin_hitl_approvals_rejected_total "
                    "Rejected HITL approval requests.",
                    "# TYPE ai_admin_hitl_approvals_rejected_total counter",
                    f"ai_admin_hitl_approvals_rejected_total {rejected_approvals}",
                ]
            )

        chain_gauge = (
            (1 if audit_chain_healthy else 0)
            if audit_chain_healthy is not None
            else cached_chain_healthy
        )
        lines.extend(
            [
                "# HELP ai_admin_audit_chain_healthy "
                "SHA-256 audit chain integrity (1=valid, 0=invalid).",
                "# TYPE ai_admin_audit_chain_healthy gauge",
                f"ai_admin_audit_chain_healthy {chain_gauge}",
            ]
        )

        if audit_events_total is not None:
            lines.extend(
                [
                    "# HELP ai_admin_audit_chain_events_total "
                    "Total events in SHA-256 audit ledger.",
                    "# TYPE ai_admin_audit_chain_events_total gauge",
                    f"ai_admin_audit_chain_events_total {audit_events_total}",
                ]
            )

        if sla_breached_messages is not None:
            lines.extend(
                [
                    "# HELP ai_admin_sla_breached_messages "
                    "Open inbox messages currently breaching SLA.",
                    "# TYPE ai_admin_sla_breached_messages gauge",
                    f"ai_admin_sla_breached_messages {sla_breached_messages}",
                ]
            )

        if active_disruptions is not None:
            lines.extend(
                [
                    "# HELP ai_admin_active_disruptions "
                    "Travel itineraries currently marked disrupted.",
                    "# TYPE ai_admin_active_disruptions gauge",
                    f"ai_admin_active_disruptions {active_disruptions}",
                ]
            )

        return "\n".join(lines) + "\n"


async def collect_live_metrics_text(registry: TelemetryRegistry, db: AsyncSession) -> str:
    """Query live HITL, SLA, travel, and SHA-256 audit-chain gauges and render Prometheus text."""
    from app.approvals.service import verify_audit_chain

    pending_approvals = int(
        (
            await db.execute(
                select(func.count(ApprovalRequest.id)).where(ApprovalRequest.status == "pending")
            )
        ).scalar_one()
        or 0
    )
    approved_approvals = int(
        (
            await db.execute(
                select(func.count(ApprovalRequest.id)).where(ApprovalRequest.status == "executed")
            )
        ).scalar_one()
        or 0
    )
    rejected_approvals = int(
        (
            await db.execute(
                select(func.count(ApprovalRequest.id)).where(ApprovalRequest.status == "rejected")
            )
        ).scalar_one()
        or 0
    )
    sla_breached_messages = int(
        (
            await db.execute(
                select(func.count(InboxMessage.id)).where(
                    InboxMessage.sla_breached.is_(True),
                    InboxMessage.triage_status.notin_(["sent", "archived"]),
                )
            )
        ).scalar_one()
        or 0
    )
    active_disruptions = int(
        (
            await db.execute(
                select(func.count(TravelItinerary.id)).where(
                    TravelItinerary.status == "disrupted"
                )
            )
        ).scalar_one()
        or 0
    )

    chain_verification = await verify_audit_chain(db)
    registry.set_audit_chain_healthy(chain_verification.valid)

    return registry.render_prometheus_text(
        pending_approvals=pending_approvals,
        approved_approvals=approved_approvals,
        rejected_approvals=rejected_approvals,
        audit_chain_healthy=chain_verification.valid,
        audit_events_total=chain_verification.total_events,
        sla_breached_messages=sla_breached_messages,
        active_disruptions=active_disruptions,
    )


telemetry_router = APIRouter(tags=["observability"])


@telemetry_router.get("/metrics", response_class=PlainTextResponse)
async def get_root_prometheus_metrics(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
) -> PlainTextResponse:
    """Expose Prometheus-formatted HTTP, HITL approval, worker, and audit-chain metrics."""
    registry = getattr(request.app.state, "metrics", None)
    if not isinstance(registry, TelemetryRegistry):
        registry = TelemetryRegistry()
    body = await collect_live_metrics_text(registry, db)
    return PlainTextResponse(
        content=body,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
