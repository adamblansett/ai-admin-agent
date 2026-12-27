import asyncio
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import verify_audit_chain
from app.briefings.embeddings import EmbeddingService
from app.core.config import Settings, get_settings
from app.core.telemetry import TelemetryRegistry
from app.db.session import DatabaseManager
from app.integrations.registry import IntegrationRegistry
from app.jobs.tasks import (
    run_auto_premeeting_briefings,
    run_sla_escalation_sweep,
    run_travel_disruption_poll,
)
from app.llm.router import LLMRouter
from app.workers.celery_app import celery_app, should_run_eager

SCHEDULER_ACTOR = "system:celery-beat"


def _run_coro[T](coro: Coroutine[Any, Any, T]) -> T:
    """Execute an async coroutine safely whether or not an event loop is already running."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(asyncio.run, coro)
        return future.result()


async def _run_with_session(
    database_url: str | None,
    fn: Callable[[AsyncSession, Settings], Coroutine[Any, Any, dict[str, Any]]],
    *,
    session: AsyncSession | None = None,
    settings_override: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings_override or get_settings()
    if session is not None:
        return await fn(session, cfg)

    effective_cfg = (
        cfg.model_copy(update={"database_url": database_url.strip(), "auto_seed_demo_data": False})
        if database_url and database_url.strip()
        else cfg
    )
    db_manager = DatabaseManager(effective_cfg)
    try:
        await db_manager.ensure_initialized()
        async with db_manager.session_factory() as db_session:
            return await fn(db_session, effective_cfg)
    finally:
        await db_manager.dispose()


async def execute_sla_correspondence_breach_sweep(
    db: AsyncSession,
    settings: Settings,
    *,
    llm_router: LLMRouter | None = None,
    metrics: TelemetryRegistry | None = None,
    triggered_by: str = SCHEDULER_ACTOR,
    trigger: str = "scheduled",
    request_id: str | None = None,
) -> dict[str, Any]:
    """Evaluate P0/P1 correspondence SLAs and prepare guarded drafts for breached threads."""
    router = llm_router or LLMRouter(settings, metrics=metrics)
    run = await run_sla_escalation_sweep(
        db,
        router,
        triggered_by=triggered_by,
        trigger=trigger,
        request_id=request_id,
    )
    if metrics is not None:
        metrics.record_worker_run("sla_correspondence_breach_sweep", run.status)
    return {
        "task": "run_sla_correspondence_breach_sweep",
        "status": run.status,
        "job_run_id": run.id,
        "summary": run.summary,
        "evaluated_messages": int(run.metrics_json.get("evaluated_messages", 0)),
        "sla_breached": int(run.metrics_json.get("sla_breached", 0)),
        "drafts_prepared": int(run.metrics_json.get("drafts_prepared", 0)),
    }


async def execute_executive_briefing_dossier_check(
    db: AsyncSession,
    settings: Settings,
    *,
    llm_router: LLMRouter | None = None,
    embedding_service: EmbeddingService | None = None,
    metrics: TelemetryRegistry | None = None,
    triggered_by: str = SCHEDULER_ACTOR,
    trigger: str = "scheduled",
    request_id: str | None = None,
) -> dict[str, Any]:
    """Synthesize cited pre-meeting dossiers for upcoming executive meetings within 48h."""
    router = llm_router or LLMRouter(settings, metrics=metrics)
    embeddings = embedding_service or EmbeddingService(settings)
    run = await run_auto_premeeting_briefings(
        db,
        router,
        embeddings,
        triggered_by=triggered_by,
        trigger=trigger,
        request_id=request_id,
    )
    if metrics is not None:
        metrics.record_worker_run("executive_briefing_dossier_check", run.status)
    return {
        "task": "run_executive_briefing_dossier_check",
        "status": run.status,
        "job_run_id": run.id,
        "summary": run.summary,
        "scanned_events": int(run.metrics_json.get("scanned_events", 0)),
        "briefings_generated": int(run.metrics_json.get("briefings_generated", 0)),
    }


async def execute_travel_disruption_alert_check(
    db: AsyncSession,
    settings: Settings,
    *,
    llm_router: LLMRouter | None = None,
    integrations: IntegrationRegistry | None = None,
    metrics: TelemetryRegistry | None = None,
    triggered_by: str = SCHEDULER_ACTOR,
    trigger: str = "scheduled",
    request_id: str | None = None,
) -> dict[str, Any]:
    """Poll active travel adapters for disruption advisories and refresh contingency options."""
    router = llm_router or LLMRouter(settings, metrics=metrics)
    registry = integrations or IntegrationRegistry(settings)
    run = await run_travel_disruption_poll(
        db,
        router,
        registry,
        triggered_by=triggered_by,
        trigger=trigger,
        request_id=request_id,
    )
    if metrics is not None:
        metrics.record_worker_run("travel_disruption_alert_check", run.status)
    return {
        "task": "run_travel_disruption_alert_check",
        "status": run.status,
        "job_run_id": run.id,
        "summary": run.summary,
        "checked_itineraries": int(run.metrics_json.get("checked_itineraries", 0)),
        "advisories_logged": int(run.metrics_json.get("advisories_logged", 0)),
        "travel_provider": str(
            run.metrics_json.get("travel_provider", registry.travel.provider_name)
        ),
    }


async def execute_audit_chain_integrity_check(
    db: AsyncSession,
    _settings: Settings,
    *,
    metrics: TelemetryRegistry | None = None,
) -> dict[str, Any]:
    """Verify every SHA-256 link in the append-only audit ledger without mutating history."""
    verification = await verify_audit_chain(db)
    task_status = "completed" if verification.valid else "integrity_alert"
    if metrics is not None:
        metrics.set_audit_chain_healthy(verification.valid)
        metrics.record_worker_run("audit_chain_integrity_check", task_status)
    return {
        "task": "run_audit_chain_integrity_check",
        "status": task_status,
        "valid": verification.valid,
        "total_events": verification.total_events,
        "broken_at_sequence": verification.broken_at_sequence,
        "reason": verification.reason,
    }


@celery_app.task(name="app.workers.tasks.run_sla_correspondence_breach_sweep")
def run_sla_correspondence_breach_sweep(database_url: str | None = None) -> dict[str, Any]:
    """Celery task: run periodic P0/P1 correspondence SLA breach sweep."""

    async def _runner(db: AsyncSession, cfg: Settings) -> dict[str, Any]:
        return await execute_sla_correspondence_breach_sweep(db, cfg)

    return _run_coro(_run_with_session(database_url, _runner))


@celery_app.task(name="app.workers.tasks.run_executive_briefing_dossier_check")
def run_executive_briefing_dossier_check(database_url: str | None = None) -> dict[str, Any]:
    """Celery task: synthesize dossiers for upcoming executive meetings."""

    async def _runner(db: AsyncSession, cfg: Settings) -> dict[str, Any]:
        return await execute_executive_briefing_dossier_check(db, cfg)

    return _run_coro(_run_with_session(database_url, _runner))


@celery_app.task(name="app.workers.tasks.run_travel_disruption_alert_check")
def run_travel_disruption_alert_check(database_url: str | None = None) -> dict[str, Any]:
    """Celery task: poll travel disruption feeds across upcoming itineraries."""

    async def _runner(db: AsyncSession, cfg: Settings) -> dict[str, Any]:
        return await execute_travel_disruption_alert_check(db, cfg)

    return _run_coro(_run_with_session(database_url, _runner))


@celery_app.task(name="app.workers.tasks.run_audit_chain_integrity_check")
def run_audit_chain_integrity_check(database_url: str | None = None) -> dict[str, Any]:
    """Celery task: verify cryptographic SHA-256 audit-chain integrity."""

    async def _runner(db: AsyncSession, cfg: Settings) -> dict[str, Any]:
        return await execute_audit_chain_integrity_check(db, cfg)

    return _run_coro(_run_with_session(database_url, _runner))


TASK_REGISTRY: dict[str, Any] = {
    "sla_correspondence_breach_sweep": run_sla_correspondence_breach_sweep,
    "executive_briefing_dossier_check": run_executive_briefing_dossier_check,
    "travel_disruption_alert_check": run_travel_disruption_alert_check,
    "audit_chain_integrity_check": run_audit_chain_integrity_check,
}


def dispatch_scheduled_task(
    task_key: str,
    *,
    database_url: str | None = None,
    settings_override: Settings | None = None,
) -> dict[str, Any]:
    """Dispatch a scheduled worker task via Celery with synchronous eager fallback."""
    if task_key not in TASK_REGISTRY:
        raise KeyError(f"Unknown scheduled worker task '{task_key}'.")

    cfg = settings_override or get_settings()
    task_obj = TASK_REGISTRY[task_key]
    kwargs: dict[str, Any] = {}
    if database_url is not None:
        kwargs["database_url"] = database_url

    if should_run_eager(cfg):
        eager_result = task_obj.apply(kwargs=kwargs)
        result_payload: dict[str, Any] = eager_result.get()
        return {
            "execution_mode": "eager",
            "task_id": str(eager_result.id),
            "result": result_payload,
        }

    async_result = task_obj.delay(**kwargs)
    return {
        "execution_mode": "queued",
        "task_id": str(async_result.id),
        "result": None,
    }
