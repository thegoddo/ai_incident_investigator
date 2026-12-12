import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, computed_field
from sqlalchemy import select, text, update
from sqlalchemy.orm import selectinload

from incident_investigator.bus import INCIDENTS, LOGS, Bus
from incident_investigator.config import Settings
from incident_investigator.db import Incident, connect
from incident_investigator.evidence import Evidence
from incident_investigator.keys import (
    ModelChoice,
    Provider,
    SavedKey,
    check_key,
    describe,
    forget_key,
    save_key,
    saved_key,
)
from incident_investigator.overview import RANGES, Overview, Range, overview
from incident_investigator.parsing import parse_logs
from incident_investigator.schemas import (
    Anomaly,
    CitedLog,
    Deviation,
    IncidentChanged,
    LogEvent,
    Report,
    Signals,
)
from incident_investigator.uploads import create_incident, find_anomalies

MAX_UPLOAD = 20 << 20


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


class Upload(BaseModel):
    logs: int
    skipped: int
    incident_id: UUID | None = Field(description="Empty if nothing in the file looks wrong")


def decode(body: bytes) -> str:
    # PowerShell saves redirected output as UTF-16.
    utf16 = body.startswith((b"\xff\xfe", b"\xfe\xff"))
    return body.decode("utf-16" if utf16 else "utf-8", errors="replace")


class IncidentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    started_at: datetime
    last_seen_at: datetime
    services: list[str]
    upload_name: str | None
    revision: int = Field(exclude=True)
    investigated_revision: int = Field(exclude=True)
    report: Report | None

    @computed_field
    @property
    def status(self) -> Literal["investigating", "investigated", "clear"]:
        if not self.services:
            return "clear"  # An uploaded file in which nothing looked wrong.
        return "investigated" if self.investigated_revision >= self.revision else "investigating"


class NewKey(BaseModel):
    provider: Provider
    api_key: Annotated[str, Field(min_length=8, max_length=512)]


class Mentions(BaseModel):
    count: int
    logs: list[LogEvent]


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

    @app.post("/v1/uploads", status_code=201)
    async def upload_file(
        request: Request, name: Annotated[str | None, Query(min_length=1, max_length=200)] = None
    ) -> Upload:
        """Analyse a log file, sent as the request body."""
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_UPLOAD:
                raise HTTPException(413, f"The file is larger than {MAX_UPLOAD >> 20} MB.")

        def read() -> tuple[list[LogEvent], int, list[Anomaly]]:
            logs, skipped = parse_logs(decode(bytes(body)), PurePath(name).stem if name else "app")
            return logs, skipped, find_anomalies(logs) if logs else []

        logs, skipped, anomalies = await asyncio.to_thread(read)
        if not logs:
            raise HTTPException(422, "No log lines found. Each one needs a timestamp.")
        incident = await create_incident(sessions, name or "pasted logs", logs, anomalies)
        if anomalies:
            await bus.publish(INCIDENTS, IncidentChanged(incident_id=incident.id))
        return Upload(logs=len(logs), skipped=skipped, incident_id=incident.id)

    @app.get("/v1/incidents", response_model=list[IncidentSummary])
    async def list_incidents(limit: Annotated[int, Query(ge=1, le=100)] = 20) -> Any:
        async with sessions() as session:
            query = select(Incident).order_by(Incident.revised_at.desc()).limit(limit)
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

    async def load_evidence(incident_id: UUID) -> Evidence:
        async with sessions() as session:
            incident = await session.get(Incident, incident_id)
        if incident is None:
            raise HTTPException(404, "Incident not found")
        return Evidence(sessions, incident)

    @app.get("/v1/incidents/{incident_id}/signals")
    async def read_signals(incident_id: UUID) -> Signals:
        return await (await load_evidence(incident_id)).signals()

    @app.get("/v1/incidents/{incident_id}/evidence")
    async def read_evidence(incident_id: UUID) -> list[CitedLog]:
        return await (await load_evidence(incident_id)).citations()

    @app.get("/v1/overview")
    async def read_overview(range: Range = "24h", upload: UUID | None = None) -> Overview:
        """Live traffic over a recent range, or all of one uploaded file when upload is given."""
        if upload is None:
            return await overview(sessions, RANGES[range])
        async with sessions() as session:
            incident = await session.get(Incident, upload)
        if incident is None or not incident.upload_name:
            raise HTTPException(404, "Upload not found")
        return await overview(sessions, upload=incident)

    @app.get("/v1/incidents/{incident_id}/mentions")
    async def read_mentions(incident_id: UUID) -> Mentions:
        """Lines that talk about a failure without being logged as errors."""
        count, logs = await (await load_evidence(incident_id)).mentions()
        return Mentions(count=count, logs=logs)

    @app.get("/v1/model")
    async def read_model() -> ModelChoice:
        return describe(settings, await saved_key(sessions))

    @app.put("/v1/model")
    async def set_model_key(key: NewKey) -> ModelChoice:
        """Keep a key after the provider accepts it. It is never sent back, only its end."""
        api_key = key.api_key.strip()
        if problem := await check_key(key.provider, api_key):
            raise HTTPException(400, problem)
        saved = SavedKey(provider=key.provider, api_key=api_key)
        await save_key(sessions, saved)
        return describe(settings, saved)

    @app.delete("/v1/model")
    async def remove_model_key() -> ModelChoice:
        await forget_key(sessions)
        return describe(settings, None)

    @app.post("/v1/incidents/{incident_id}/investigate", status_code=202)
    async def investigate_again(incident_id: UUID) -> None:
        """Ask again, for example after a key was added. The old report is dropped."""
        async with sessions.begin() as session:
            incident = await session.get(Incident, incident_id)
            if incident is None:
                raise HTTPException(404, "Incident not found")
            if not incident.services:
                raise HTTPException(
                    409, "Nothing went wrong in this file, so there is nothing to ask"
                )
            await session.execute(
                update(Incident)
                .where(Incident.id == incident_id)
                .values(report=None, investigated_revision=incident.revision - 1)
            )
        await bus.publish(INCIDENTS, IncidentChanged(incident_id=incident_id))

    @app.get("/health")
    async def health() -> dict[str, str]:
        async with sessions() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app
