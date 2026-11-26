from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
async def test_app() -> AsyncIterator[FastAPI]:
    """Create an isolated in-memory FastAPI instance without demo seed data."""
    cfg = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        llm_default_provider="mock",
        rate_limit_enabled=False,
        redis_rate_limit_enabled=False,
        auto_seed_demo_data=False,
        auth_required=True,
    )
    application = create_app(cfg)
    await application.state.db.ensure_initialized()
    try:
        yield application
    finally:
        await application.state.db.dispose()


@pytest.fixture
async def client(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Authenticated executive HTTP client bound to an empty in-memory app instance."""
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        reg = await async_client.post(
            "/api/v1/auth/register",
            json={
                "name": "Maya Lin",
                "email": "maya.lin@acme-exec.example",
                "password": "ExecStrongPassword2026!",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        async_client.headers["Authorization"] = f"Bearer {token}"
        yield async_client


@pytest.fixture
async def seeded_app() -> AsyncIterator[FastAPI]:
    """Create an isolated in-memory FastAPI instance populated with demo seed data."""
    cfg = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        llm_default_provider="mock",
        rate_limit_enabled=False,
        redis_rate_limit_enabled=False,
        auto_seed_demo_data=True,
        auth_required=True,
    )
    application = create_app(cfg)
    await application.state.db.ensure_initialized()
    try:
        yield application
    finally:
        await application.state.db.dispose()


@pytest.fixture
async def seeded_client(seeded_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Authenticated executive HTTP client bound to a seeded in-memory app instance."""
    transport = ASGITransport(app=seeded_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        login = await async_client.post(
            "/api/v1/auth/login",
            json={
                "email": "maya.lin@acme-exec.example",
                "password": seeded_app.state.settings.demo_seed_password,
            },
        )
        assert login.status_code == 200
        async_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        yield async_client


@pytest.fixture
async def assistant_client(seeded_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Authenticated assistant-role HTTP client for RBAC negative tests."""
    transport = ASGITransport(app=seeded_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        login = await async_client.post(
            "/api/v1/auth/login",
            json={
                "email": "alex.assistant@acme-exec.example",
                "password": seeded_app.state.settings.demo_seed_password,
            },
        )
        assert login.status_code == 200
        async_client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        yield async_client


@pytest.fixture
async def anon_client(seeded_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Unauthenticated HTTP client bound to a seeded in-memory app instance."""
    transport = ASGITransport(app=seeded_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
