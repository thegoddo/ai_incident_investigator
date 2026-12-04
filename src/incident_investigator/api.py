from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, computed_field
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from incident_investigator.bus import LOGS, Bus
from incident_investigator.config import Settings
from incident_investigator.db import Incident, connect
from incident_investigator.schemas import Deviation, LogEvent, Report


def not_from_the_future(log: LogEvent) -> LogEvent:
    # The detector takes its clock from the logs, so one bad timestamp would skew it.
    if log.timestamp > datetime.now(UTC) + timedelta(minutes=1):
        raise ValueError("timestamp is in the future")
    return log


class LogBatch(BaseModel):
    logs: list[Annotated[LogEvent, AfterValidator(not_from_the_future)]] = Field(
        min_length=1, max_length=1000
    )


class Accepted(BaseModel):
    accepted: int


class IncidentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    started_at: datetime
    last_seen_at: datetime
    services: list[str]
    revision: int = Field(exclude=True)
    investigated_revision: int = Field(exclude=True)
    report: Report | None

    @computed_field
    @property
    def status(self) -> Literal["investigating", "investigated"]:
        return "investigated" if self.investigated_revision >= self.revision else "investigating"


class AnomalyView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    service: str
    window_start: datetime
    window_end: datetime
    score: float
    deviations: list[Deviation]


class IncidentDetail(IncidentSummary):
    anomalies: list[AnomalyView]


def create_app(settings: Settings) -> FastAPI:
    engine, sessions = connect(settings)
    bus = Bus(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with bus:
            yield
        await engine.dispose()

    app = FastAPI(title="AI Incident Investigator", lifespan=lifespan)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    @app.post("/v1/logs", status_code=202)
    async def ingest_logs(batch: LogBatch) -> Accepted:
        await bus.publish(LOGS, *batch.logs)
        return Accepted(accepted=len(batch.logs))

    @app.get("/v1/incidents", response_model=list[IncidentSummary])
    async def list_incidents(limit: Annotated[int, Query(ge=1, le=100)] = 20) -> Any:
        async with sessions() as session:
            query = select(Incident).order_by(Incident.started_at.desc()).limit(limit)
            return list(await session.scalars(query))

    @app.get("/v1/incidents/{incident_id}", response_model=IncidentDetail)
    async def read_incident(incident_id: UUID) -> Any:
        async with sessions() as session:
            incident = await session.get(
                Incident, incident_id, options=[selectinload(Incident.anomalies)]
            )
        if incident is None:
            raise HTTPException(404, "Incident not found")
        return incident

    @app.get("/health")
    async def health() -> dict[str, str]:
        async with sessions() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app
