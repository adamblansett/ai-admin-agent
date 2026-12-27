from typing import Any

from celery import Celery
from celery.schedules import crontab

from app.core.config import Settings, get_settings

BEAT_SCHEDULE: dict[str, dict[str, Any]] = {
    "periodic-sla-correspondence-breach-sweep": {
        "task": "app.workers.tasks.run_sla_correspondence_breach_sweep",
        "schedule": crontab(minute="*/15"),
    },
    "periodic-executive-briefing-dossier-check": {
        "task": "app.workers.tasks.run_executive_briefing_dossier_check",
        "schedule": crontab(minute=0, hour="*/2"),
    },
    "periodic-travel-disruption-alert-check": {
        "task": "app.workers.tasks.run_travel_disruption_alert_check",
        "schedule": crontab(minute="*/30"),
    },
    "periodic-audit-chain-integrity-check": {
        "task": "app.workers.tasks.run_audit_chain_integrity_check",
        "schedule": crontab(minute=15),
    },
}

SCHEDULE_DESCRIPTIONS: dict[str, str] = {
    "periodic-sla-correspondence-breach-sweep": (
        "Every 15 minutes P0/P1 correspondence SLA breach sweep and guarded draft preparation."
    ),
    "periodic-executive-briefing-dossier-check": (
        "Every 2 hours upcoming executive meeting check and cited briefing dossier synthesis."
    ),
    "periodic-travel-disruption-alert-check": (
        "Every 30 minutes travel disruption alert poll and AI contingency plan refresh."
    ),
    "periodic-audit-chain-integrity-check": (
        "Hourly cryptographic SHA-256 audit-chain tamper-evidence verification."
    ),
}


def should_run_eager(cfg: Settings) -> bool:
    """Return True when Celery tasks should execute synchronously offline without Redis."""
    if cfg.task_execution_mode == "inline":
        return True
    if cfg.celery_task_always_eager:
        return True
    broker = (cfg.celery_broker_url or cfg.redis_url).strip()
    return not broker


def create_celery_app(settings_override: Settings | None = None) -> Celery:
    """Create and configure a Celery instance with Beat schedules and offline eager fallback."""
    cfg = settings_override or get_settings()
    eager = should_run_eager(cfg)
    broker_url = (cfg.celery_broker_url or cfg.redis_url).strip() or "memory://"
    result_backend = cfg.celery_result_backend.strip() or (
        "cache+memory://" if eager else broker_url
    )

    app = Celery(
        "ai_admin_agent",
        broker=broker_url if not eager else "memory://",
        backend=result_backend if not eager else "cache+memory://",
        include=["app.workers.tasks"],
    )
    app.conf.update(
        timezone="UTC",
        enable_utc=True,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_always_eager=eager,
        task_eager_propagates=True,
        task_store_eager_result=True,
        task_track_started=True,
        worker_prefetch_multiplier=1,
        task_acks_late=True,
        broker_connection_retry_on_startup=True,
        beat_schedule=BEAT_SCHEDULE,
    )
    return app


celery_app: Celery = create_celery_app()
