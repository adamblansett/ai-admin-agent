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
        auto_seed_demo_data=False,
    )
    application = create_app(cfg)
    await application.state.db.ensure_initialized()
    try:
        yield application
    finally:
        await application.state.db.dispose()


@pytest.fixture
async def client(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTP client bound to an empty in-memory app instance."""
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


@pytest.fixture
async def seeded_app() -> AsyncIterator[FastAPI]:
    """Create an isolated in-memory FastAPI instance populated with demo seed data."""
    cfg = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        llm_default_provider="mock",
        rate_limit_enabled=False,
        auto_seed_demo_data=True,
    )
    application = create_app(cfg)
    await application.state.db.ensure_initialized()
    try:
        yield application
    finally:
        await application.state.db.dispose()


@pytest.fixture
async def seeded_client(seeded_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """HTTP client bound to a seeded in-memory app instance."""
    transport = ASGITransport(app=seeded_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
