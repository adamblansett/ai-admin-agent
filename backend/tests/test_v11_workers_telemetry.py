from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from app.core.config import Settings
from app.db.models import AuditEvent
from app.db.session import DatabaseManager
from app.main import create_app
from app.workers.celery_app import BEAT_SCHEDULE, create_celery_app
from app.workers.tasks import TASK_REGISTRY, dispatch_scheduled_task


def test_celery_beat_schedule_and_offline_eager_config() -> None:
    cfg = Settings(
        app_env="test",
        task_execution_mode="inline",
        celery_task_always_eager=True,
        redis_url="",
    )
    app = create_celery_app(cfg)
    assert app.conf.task_always_eager is True
    assert app.conf.timezone == "UTC"
    assert set(BEAT_SCHEDULE.keys()) == {
        "periodic-sla-correspondence-breach-sweep",
        "periodic-executive-briefing-dossier-check",
        "periodic-travel-disruption-alert-check",
        "periodic-audit-chain-integrity-check",
    }
    assert set(TASK_REGISTRY.keys()) == {
        "sla_correspondence_breach_sweep",
        "executive_briefing_dossier_check",
        "travel_disruption_alert_check",
        "audit_chain_integrity_check",
    }


@pytest.mark.asyncio
async def test_worker_schedules_and_manual_task_runs_with_rbac(
    seeded_client: AsyncClient,
    assistant_client: AsyncClient,
    anon_client: AsyncClient,
) -> None:
    # Unauthenticated rejected
    assert (await anon_client.get("/api/v1/workers/schedules")).status_code == 401
    assert (
        await anon_client.post("/api/v1/workers/tasks/audit_chain_integrity_check/run")
    ).status_code == 401

    # Authenticated user can inspect schedules
    sched_res = await seeded_client.get("/api/v1/workers/schedules")
    assert sched_res.status_code == 200
    schedules = sched_res.json()
    assert len(schedules) == 4
    task_keys = {item["task_key"] for item in schedules}
    assert task_keys == {
        "sla_correspondence_breach_sweep",
        "executive_briefing_dossier_check",
        "travel_disruption_alert_check",
        "audit_chain_integrity_check",
    }
    for item in schedules:
        assert item["schedule"]
        assert item["description"]

    # Assistant role cannot trigger worker tasks (RBAC 403)
    forbidden = await assistant_client.post(
        "/api/v1/workers/tasks/sla_correspondence_breach_sweep/run"
    )
    assert forbidden.status_code == 403

    # Unknown task returns 404
    missing = await seeded_client.post("/api/v1/workers/tasks/nonexistent_task/run")
    assert missing.status_code == 404

    # Seed an overdue P1 message and an upcoming meeting within 24h to verify real task work
    overdue_time = (datetime.now(UTC) - timedelta(hours=5)).isoformat()
    msg_res = await seeded_client.post(
        "/api/v1/triage/messages",
        json={
            "sender_name": "Jordan Patel",
            "sender_email": "jordan.patel@board-partner.example",
            "subject": "Urgent Board Scheduling Sync Request",
            "body": "Need confirmation on tomorrow's executive briefing time slot.",
            "received_utc": overdue_time,
        },
    )
    assert msg_res.status_code == 201

    soon_start = (datetime.now(UTC) + timedelta(hours=8)).replace(
        minute=0, second=0, microsecond=0
    )
    soon_end = soon_start + timedelta(minutes=30)
    evt_res = await seeded_client.post(
        "/api/v1/scheduling/events",
        json={
            "title": "Upcoming Q1 Board Briefing Check",
            "start_utc": soon_start.isoformat(),
            "end_utc": soon_end.isoformat(),
            "override_protected": True,
        },
    )
    assert evt_res.status_code == 201

    # 1. P0/P1 SLA correspondence breach sweep
    sla_res = await seeded_client.post(
        "/api/v1/workers/tasks/sla_correspondence_breach_sweep/run"
    )
    assert sla_res.status_code == 200
    sla_payload = sla_res.json()
    assert sla_payload["execution_mode"] == "inline"
    assert sla_payload["result"]["status"] == "completed"
    assert sla_payload["result"]["drafts_prepared"] >= 1
    assert sla_payload["result"]["sla_breached"] >= 1

    # 2. Upcoming executive briefing dossier generation check
    brf_res = await seeded_client.post(
        "/api/v1/workers/tasks/executive_briefing_dossier_check/run"
    )
    assert brf_res.status_code == 200
    brf_payload = brf_res.json()
    assert brf_payload["result"]["status"] == "completed"
    assert brf_payload["result"]["briefings_generated"] >= 1

    # 3. Travel disruption alert check
    trv_res = await seeded_client.post(
        "/api/v1/workers/tasks/travel_disruption_alert_check/run"
    )
    assert trv_res.status_code == 200
    trv_payload = trv_res.json()
    assert trv_payload["result"]["status"] == "completed"
    assert trv_payload["result"]["checked_itineraries"] >= 2

    # 4. SHA-256 audit-chain integrity verification
    aud_res = await seeded_client.post(
        "/api/v1/workers/tasks/audit_chain_integrity_check/run"
    )
    assert aud_res.status_code == 200
    aud_payload = aud_res.json()
    assert aud_payload["result"]["status"] == "completed"
    assert aud_payload["result"]["valid"] is True
    assert aud_payload["result"]["total_events"] >= 4


@pytest.mark.asyncio
async def test_celery_eager_dispatch_executes_all_tasks_offline_without_redis(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "celery_offline_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"
    cfg = Settings(
        app_env="test",
        database_url=db_url,
        llm_default_provider="mock",
        auto_seed_demo_data=True,
        task_execution_mode="inline",
        celery_task_always_eager=True,
        redis_url="",
    )
    manager = DatabaseManager(cfg)
    try:
        await manager.ensure_initialized()
    finally:
        await manager.dispose()

    for task_key in sorted(TASK_REGISTRY.keys()):
        dispatched = dispatch_scheduled_task(
            task_key,
            database_url=db_url,
            settings_override=cfg,
        )
        assert dispatched["execution_mode"] == "eager"
        assert dispatched["task_id"]
        assert dispatched["result"]["status"] == "completed"

    with pytest.raises(KeyError, match="Unknown scheduled worker task"):
        dispatch_scheduled_task("does_not_exist", database_url=db_url, settings_override=cfg)


@pytest.mark.asyncio
async def test_prometheus_metrics_endpoint_tracks_http_hitl_workers_and_audit_health(
    seeded_app: FastAPI,
    seeded_client: AsyncClient,
) -> None:
    # Trigger a worker task so worker run counters populate
    run_res = await seeded_client.post(
        "/api/v1/workers/tasks/audit_chain_integrity_check/run"
    )
    assert run_res.status_code == 200

    # Scrape root /metrics before approving a pending HITL request
    before_res = await seeded_client.get("/metrics")
    assert before_res.status_code == 200
    assert "text/plain" in before_res.headers["content-type"]
    before_text = before_res.text

    assert "ai_admin_http_requests_total" in before_text
    assert "ai_admin_http_request_duration_seconds_sum" in before_text
    assert "ai_admin_http_request_duration_seconds_count" in before_text
    assert (
        'ai_admin_worker_runs_total{task_key="audit_chain_integrity_check",status="completed"} 1'
        in before_text
    )
    assert "ai_admin_audit_chain_healthy 1" in before_text

    # Confirm pending approvals gauge > 0, then approve one and verify counters update
    pending_list = (await seeded_client.get("/api/v1/approvals?status=pending")).json()
    assert len(pending_list) >= 1
    pending_count_before = len(pending_list)
    assert f"ai_admin_hitl_approvals_pending {pending_count_before}" in before_text

    target_approval = pending_list[0]
    approve_res = await seeded_client.post(
        f"/api/v1/approvals/{target_approval['id']}/decision",
        json={"decision": "approve", "review_note": "Approved in v1.1 telemetry test"},
    )
    assert approve_res.status_code == 200

    after_res = await seeded_client.get("/metrics")
    assert after_res.status_code == 200
    after_text = after_res.text
    assert f"ai_admin_hitl_approvals_pending {pending_count_before - 1}" in after_text
    assert "ai_admin_hitl_approvals_approved_total 1" in after_text
    assert (
        f'ai_admin_approval_decisions_total{{domain="{target_approval["domain"]}",'
        'decision="approve"} 1'
        in after_text
    )

    # Also verify /api/v1/metrics matches the live telemetry metrics
    v1_metrics = await seeded_client.get("/api/v1/metrics")
    assert v1_metrics.status_code == 200
    assert "ai_admin_audit_chain_healthy 1" in v1_metrics.text
    assert "ai_admin_worker_runs_total" in v1_metrics.text

    # Tamper with an audit event and confirm both worker integrity check and /metrics detect it
    async with seeded_app.state.db.session_factory() as session:
        await session.execute(
            update(AuditEvent)
            .where(AuditEvent.sequence == 1)
            .values(event_hash="f" * 64)
        )
        await session.commit()

    tampered_worker = await seeded_client.post(
        "/api/v1/workers/tasks/audit_chain_integrity_check/run"
    )
    assert tampered_worker.status_code == 200
    assert tampered_worker.json()["result"]["valid"] is False
    assert tampered_worker.json()["result"]["status"] == "integrity_alert"

    tampered_metrics = await seeded_client.get("/metrics")
    assert tampered_metrics.status_code == 200
    assert "ai_admin_audit_chain_healthy 0" in tampered_metrics.text
    assert (
        'ai_admin_worker_runs_total{task_key="audit_chain_integrity_check",'
        'status="integrity_alert"} 1'
        in tampered_metrics.text
    )


@pytest.mark.asyncio
async def test_root_metrics_endpoint_is_exempt_from_rate_limit() -> None:
    limited = create_app(
        Settings(
            app_env="test",
            database_url="sqlite+aiosqlite:///:memory:",
            rate_limit_enabled=True,
            redis_rate_limit_enabled=False,
            rate_limit_requests_per_minute=1,
            auto_seed_demo_data=False,
        )
    )
    try:
        transport = ASGITransport(app=limited)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/api/v1/auth/demo-info")).status_code == 200
            assert (await client.get("/api/v1/auth/demo-info")).status_code == 429

            metrics_res = await client.get("/metrics")
            assert metrics_res.status_code == 200
            assert "ai_admin_http_requests_total" in metrics_res.text
            assert "ai_admin_audit_chain_healthy 1" in metrics_res.text
    finally:
        await limited.state.db.dispose()
