from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_roles
from app.briefings.embeddings import EmbeddingService
from app.briefings.service import get_embedding_service
from app.core.config import Settings, get_settings
from app.core.telemetry import TelemetryRegistry
from app.db.session import get_db_session
from app.integrations.registry import IntegrationRegistry, get_integrations
from app.llm.router import LLMRouter, get_llm_router
from app.workers.celery_app import BEAT_SCHEDULE, SCHEDULE_DESCRIPTIONS, should_run_eager
from app.workers.tasks import (
    TASK_REGISTRY,
    dispatch_scheduled_task,
    execute_audit_chain_integrity_check,
    execute_executive_briefing_dossier_check,
    execute_sla_correspondence_breach_sweep,
    execute_travel_disruption_alert_check,
)

router = APIRouter(prefix="/workers", tags=["workers"])


class ScheduledWorkerItemOut(BaseModel):
    schedule_name: str
    task_name: str
    task_key: str
    schedule: str
    description: str


class ScheduledTaskRunOut(BaseModel):
    task_key: str
    execution_mode: str
    task_id: str | None = None
    result: dict[str, Any] | None = None


_TASK_NAME_TO_KEY: dict[str, str] = {
    "app.workers.tasks.run_sla_correspondence_breach_sweep": "sla_correspondence_breach_sweep",
    "app.workers.tasks.run_executive_briefing_dossier_check": "executive_briefing_dossier_check",
    "app.workers.tasks.run_travel_disruption_alert_check": "travel_disruption_alert_check",
    "app.workers.tasks.run_audit_chain_integrity_check": "audit_chain_integrity_check",
}


@router.get("/schedules", response_model=list[ScheduledWorkerItemOut])
async def list_worker_schedules(
    _current_user: AuthenticatedUser = Depends(get_current_user),
) -> list[ScheduledWorkerItemOut]:
    """List configured Celery Beat periodic administrative worker schedules."""
    items: list[ScheduledWorkerItemOut] = []
    for name, entry in BEAT_SCHEDULE.items():
        task_name = str(entry["task"])
        items.append(
            ScheduledWorkerItemOut(
                schedule_name=name,
                task_name=task_name,
                task_key=_TASK_NAME_TO_KEY.get(task_name, name),
                schedule=str(entry["schedule"]),
                description=SCHEDULE_DESCRIPTIONS.get(name, ""),
            )
        )
    return items


@router.post("/tasks/{task_key}/run", response_model=ScheduledTaskRunOut)
async def run_scheduled_worker_task(
    task_key: str,
    request: Request,
    reviewer: AuthenticatedUser = Depends(require_roles("executive", "chief_of_staff", "admin")),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    llm_router: LLMRouter = Depends(get_llm_router),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    integrations: IntegrationRegistry = Depends(get_integrations),
) -> ScheduledTaskRunOut:
    """Trigger a scheduled worker task via Celery or inline synchronous fallback."""
    if task_key not in TASK_REGISTRY:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Scheduled worker task '{task_key}' not found. "
                f"Valid keys: {', '.join(sorted(TASK_REGISTRY))}."
            ),
        )

    metrics: TelemetryRegistry | None = getattr(request.app.state, "metrics", None)
    request_id = getattr(request.state, "request_id", None)

    if should_run_eager(settings):
        if task_key == "sla_correspondence_breach_sweep":
            result = await execute_sla_correspondence_breach_sweep(
                db,
                settings,
                llm_router=llm_router,
                metrics=metrics,
                triggered_by=reviewer.actor_label,
                trigger="manual",
                request_id=request_id,
            )
        elif task_key == "executive_briefing_dossier_check":
            result = await execute_executive_briefing_dossier_check(
                db,
                settings,
                llm_router=llm_router,
                embedding_service=embedding_service,
                metrics=metrics,
                triggered_by=reviewer.actor_label,
                trigger="manual",
                request_id=request_id,
            )
        elif task_key == "travel_disruption_alert_check":
            result = await execute_travel_disruption_alert_check(
                db,
                settings,
                llm_router=llm_router,
                integrations=integrations,
                metrics=metrics,
                triggered_by=reviewer.actor_label,
                trigger="manual",
                request_id=request_id,
            )
        else:
            result = await execute_audit_chain_integrity_check(
                db,
                settings,
                metrics=metrics,
            )

        return ScheduledTaskRunOut(
            task_key=task_key,
            execution_mode="inline",
            task_id=None,
            result=result,
        )

    dispatched = dispatch_scheduled_task(
        task_key,
        database_url=settings.database_url,
        settings_override=settings,
    )
    if metrics is not None:
        metrics.record_worker_run(task_key, str(dispatched["execution_mode"]))
    return ScheduledTaskRunOut(
        task_key=task_key,
        execution_mode=str(dispatched["execution_mode"]),
        task_id=dispatched["task_id"],
        result=dispatched["result"],
    )
