import asyncio
from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.base import Base
from app.db.seed import seed_demo_data


class DatabaseManager:
    """Manages the async SQLAlchemy engine, schema initialization, and sessions."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine = self._build_engine(settings.database_url)
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        self._init_lock = asyncio.Lock()
        self._initialized = False

    @staticmethod
    def _build_engine(database_url: str) -> AsyncEngine:
        if ":memory:" in database_url:
            return create_async_engine(
                database_url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
                future=True,
            )
        if database_url.startswith("sqlite"):
            return create_async_engine(
                database_url,
                connect_args={"check_same_thread": False},
                pool_pre_ping=True,
                future=True,
            )
        return create_async_engine(
            database_url,
            pool_pre_ping=True,
            future=True,
        )

    async def ensure_initialized(self) -> None:
        """Create database tables idempotently and optionally seed demo data."""
        if self._initialized:
            return
        async with self._init_lock:
            if self._initialized:
                return
            import app.db.models  # noqa: F401  Ensure metadata is registered

            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            if self.settings.auto_seed_demo_data:
                async with self.session_factory() as session:
                    await seed_demo_data(session, self.settings.default_executive_timezone)

            self._initialized = True

    async def check_connection(self) -> bool:
        """Verify database connectivity with a lightweight SELECT 1 probe."""
        await self.ensure_initialized()
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True

    async def dispose(self) -> None:
        """Close pooled database connections on shutdown."""
        await self.engine.dispose()


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield an initialized async database session bound to app.state.db."""
    db: DatabaseManager = request.app.state.db
    await db.ensure_initialized()
    async with db.session_factory() as session:
        yield session
