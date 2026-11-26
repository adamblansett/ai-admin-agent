from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class BackgroundJobRunRead(BaseModel):
    """Serialized record of a scheduled or manually triggered automation sweep."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    job_name: str
    status: str
    trigger: str
    triggered_by: str
    summary: str
    metrics_json: dict[str, Any]
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime
