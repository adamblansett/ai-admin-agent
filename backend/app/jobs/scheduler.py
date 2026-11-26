import asyncio
import contextlib

import structlog

from app.briefings.embeddings import EmbeddingService
from app.core.config import Settings
from app.db.session import DatabaseManager
from app.integrations.registry import IntegrationRegistry
from app.jobs.tasks import SUPPORTED_JOBS, execute_named_job
from app.llm.router import LLMRouter

logger = structlog.get_logger(__name__)


class BackgroundJobScheduler:
    """Lightweight asyncio periodic runner for background automation sweeps."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseManager,
        llm_router: LLMRouter,
        embedding_service: EmbeddingService,
        integrations: IntegrationRegistry,
    ) -> None:
        self.settings = settings
        self.db = db
        self.llm_router = llm_router
        self.embedding_service = embedding_service
        self.integrations = integrations
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        if not self.settings.background_scheduler_enabled or self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="ai-admin-bg-scheduler")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _loop(self) -> None:
        interval = max(15, self.settings.background_poll_interval_seconds)
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                break
            except TimeoutError:
                pass

            try:
                await self.db.ensure_initialized()
                async with self.db.session_factory() as session:
                    for job_name in sorted(SUPPORTED_JOBS):
                        await execute_named_job(
                            job_name,
                            db=session,
                            llm_router=self.llm_router,
                            embedding_service=self.embedding_service,
                            integrations=self.integrations,
                            triggered_by="system:scheduler",
                            trigger="scheduled",
                        )
            except Exception as exc:
                logger.warning("background_scheduler_cycle_failed", error=str(exc))
