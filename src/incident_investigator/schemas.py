"""Messages that travel between the API, Kafka and the workers."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, Field, field_validator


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

    @field_validator("service", "message", "trace_id")
    @classmethod
    def drop_nul_bytes(cls, value: str | None) -> str | None:
        return value and value.replace("\x00", "")  # PostgreSQL cannot store them.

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


class Citation(BaseModel):
    log_id: UUID
    shows: str = Field(description="What this log line proves, in one sentence")


class Findings(BaseModel):
    """The result of an investigation."""

    summary: str = Field(description="What happened and who was affected, in 1-3 sentences")
    root_cause_service: str
    root_cause: str = Field(description="What went wrong in that service")
    confidence: Literal["low", "medium", "high"]
    evidence: list[Citation] = Field(min_length=1, description="Log lines that support this")
    next_steps: list[str] = Field(description="Concrete actions for the on-call engineer")


class Report(Findings):
    method: Literal["agent", "statistical"]
    evidence: list[Citation]


class Reading(BaseModel):
    """One service during one short stretch of time."""

    count: int = 0
    errors: int = 0
    p95_latency_ms: float | None = None


class Signals(BaseModel):
    start: datetime
    bucket_seconds: int
    services: dict[str, list[Reading]]


class CitedLog(BaseModel):
    shows: str
    log: LogEvent
    request: list[LogEvent] = Field(
        description="The log lines of the same request, or those leading up to it, oldest first"
    )
