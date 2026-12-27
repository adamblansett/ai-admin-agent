from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.api.v1.overview import router as overview_router
from app.approvals.router import router as approvals_router
from app.auth.router import router as auth_router
from app.briefings.router import router as briefings_router
from app.core.observability import metrics_router
from app.integrations.router import router as integrations_router
from app.jobs.router import router as jobs_router
from app.scheduling.router import router as scheduling_router
from app.travel.router import router as travel_router
from app.triage.router import router as triage_router
from app.workers.router import router as workers_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(metrics_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(overview_router)
api_v1_router.include_router(scheduling_router)
api_v1_router.include_router(travel_router)
api_v1_router.include_router(briefings_router)
api_v1_router.include_router(triage_router)
api_v1_router.include_router(approvals_router)
api_v1_router.include_router(jobs_router)
api_v1_router.include_router(workers_router)
api_v1_router.include_router(integrations_router)
