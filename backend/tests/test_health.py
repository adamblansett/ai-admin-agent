import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import app, create_app


@pytest.mark.asyncio
async def test_health_and_readiness_endpoints() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for path in ("/api/v1/health", "/api/v1/health/live", "/api/v1/health/ready"):
            response = await client.get(path)
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ok"
            assert data["service"] == "ai-admin-agent"
            assert data["app_name"] == "AI Administrative Agent"
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["x-frame-options"] == "DENY"


def test_production_security_validation_rejects_default_secret() -> None:
    insecure = Settings(app_env="production")
    with pytest.raises(RuntimeError, match="AUTH_SECRET_KEY"):
        create_app(insecure)


def test_production_security_validation_rejects_wildcard_cors() -> None:
    insecure = Settings(
        app_env="production",
        auth_secret_key="a-very-strong-production-secret-key-at-least-32-bytes",
        cors_origins="*",
    )
    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        create_app(insecure)


def test_production_security_validation_rejects_auth_disabled_and_default_webhook() -> None:
    no_auth = Settings(
        app_env="production",
        auth_secret_key="a-very-strong-production-secret-key-at-least-32-bytes",
        auth_required=False,
    )
    with pytest.raises(RuntimeError, match="AUTH_REQUIRED"):
        create_app(no_auth)

    bad_webhook = Settings(
        app_env="production",
        auth_secret_key="a-very-strong-production-secret-key-at-least-32-bytes",
        travel_provider="webhook",
    )
    with pytest.raises(RuntimeError, match="TRAVEL_WEBHOOK_SECRET"):
        create_app(bad_webhook)


@pytest.mark.asyncio
async def test_rate_limit_blocks_excess_requests_and_skips_health() -> None:
    limited = create_app(
        Settings(
            app_env="test",
            database_url="sqlite+aiosqlite:///:memory:",
            rate_limit_enabled=True,
            redis_rate_limit_enabled=False,
            rate_limit_requests_per_minute=2,
            auto_seed_demo_data=False,
        )
    )
    try:
        transport = ASGITransport(app=limited)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/api/v1/auth/demo-info")).status_code == 200
            assert (await client.get("/api/v1/auth/demo-info")).status_code == 200
            blocked = await client.get("/api/v1/auth/demo-info")
            assert blocked.status_code == 429
            assert "retry-after" in blocked.headers

            # Health and metrics probes must remain exempt from rate limiting
            assert (await client.get("/api/v1/health/live")).status_code == 200
            metrics_res = await client.get("/api/v1/metrics")
            assert metrics_res.status_code == 200
            assert "ai_admin_http_requests_total" in metrics_res.text
    finally:
        await limited.state.db.dispose()


@pytest.mark.asyncio
async def test_seeded_overview_aggregates_all_domains(seeded_client: AsyncClient) -> None:
    response = await seeded_client.get("/api/v1/overview")
    assert response.status_code == 200
    data = response.json()
    assert data["executive_name"] == "Maya Lin"
    assert data["upcoming_events_count"] >= 5
    assert data["scheduling_conflicts_count"] >= 1
    assert data["itineraries_count"] == 2
    assert data["active_disruptions_count"] >= 1
    assert data["briefings_count"] >= 1
    assert data["context_documents_count"] == 5
    assert data["open_messages_count"] == 5
    assert data["pending_approvals_count"] >= 1
    assert data["audit_chain_valid"] is True
    assert data["llm_provider"] == "mock"
    assert data["pii_redaction_enabled"] is True
