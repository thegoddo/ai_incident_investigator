"""Messages that travel between the API, Kafka and the workers."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, Field


class Level(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogEvent(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    timestamp: AwareDatetime
    service: str = Field(min_length=1, max_length=100)
    level: Level = Level.INFO
    message: str = Field(max_length=8000)
    trace_id: str | None = Field(default=None, max_length=64)
    latency_ms: float | None = Field(default=None, ge=0)

    @property
    def is_error(self) -> bool:
        return self.level in (Level.ERROR, Level.CRITICAL)


class Deviation(BaseModel):
    """One metric that left its normal range, and by how much."""

    metric: Literal["log_count", "error_rate", "p95_latency_ms"]
    value: float
    baseline: float
    z_score: float


class Anomaly(BaseModel):
    id: UUID
    service: str
    window_start: datetime
    window_end: datetime
    score: float
    deviations: list[Deviation]
    related_services: list[str] = []


class IncidentChanged(BaseModel):
    """Published when an incident opens or spreads to another service."""

    incident_id: UUID
