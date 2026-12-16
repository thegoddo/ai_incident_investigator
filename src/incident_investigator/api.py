from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, computed_field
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
    takes_own_keys,
)
from incident_investigator.local import LocalInvestigator
from incident_investigator.overview import RANGES, Overview, Range, overview
from incident_investigator.schemas import (
    CitedLog,
    Deviation,
    IncidentChanged,
    LogEvent,
    Report,
    Signals,
)
from incident_investigator.uploads import NoLogs, save_upload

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


class Mode(BaseModel):
    live: bool = Field(description="Whether logs can be streamed in, or only uploaded as files")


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
    bus = Bus(settings) if settings.live else None
    local = None if settings.live else LocalInvestigator(sessions, settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with bus or local:
            yield
        await engine.dispose()

    app = FastAPI(title="AI Incident Investigator", lifespan=lifespan)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="health")

    def own_key(
        x_model_provider: Annotated[Provider | None, Header()] = None,
        x_model_key: Annotated[SecretStr | None, Header(max_length=512)] = None,
    ) -> SavedKey | None:
        """The key of a visitor to the public demo, for this one request."""
        if not (takes_own_keys(settings) and x_model_provider and x_model_key):
            return None
        return SavedKey(provider=x_model_provider, api_key=x_model_key)

    OwnKey = Annotated[SavedKey | None, Depends(own_key)]

    async def request_investigation(incident_id: UUID, key: SavedKey | None) -> None:
        if bus:
            await bus.publish(INCIDENTS, IncidentChanged(incident_id=incident_id))
        else:
            local.start(incident_id, key)

    # Dependencies, so that a refusal comes before any complaint about the request body.
    def live_only() -> None:
        if not settings.live:
            raise HTTPException(503, "The live feed is off in this demo. Upload a file instead.")

    def key_changes_only() -> None:
        if not settings.allow_key_changes:
            raise HTTPException(403, "The API key cannot be changed in this demo.")

    @app.get("/v1/mode")
    async def read_mode() -> Mode:
        return Mode(live=settings.live)

    @app.post("/v1/logs", status_code=202, dependencies=[Depends(live_only)])
    async def ingest_logs(batch: LogBatch) -> Accepted:
        await bus.publish(LOGS, *batch.logs)
        return Accepted(accepted=len(batch.logs))

    @app.post("/v1/uploads", status_code=201)
    async def upload_file(
        request: Request,
        own: OwnKey,
        name: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ) -> Upload:
        """Analyse a log file, sent as the request body."""
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_UPLOAD:
                raise HTTPException(413, f"The file is larger than {MAX_UPLOAD >> 20} MB.")

        try:
            incident, logs, skipped = await save_upload(sessions, name, bytes(body))
        except NoLogs as error:
            raise HTTPException(422, str(error)) from error
        if incident.services:
            await request_investigation(incident.id, own)
        return Upload(logs=logs, skipped=skipped, incident_id=incident.id)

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

    @app.put("/v1/model", dependencies=[Depends(key_changes_only)])
    async def set_model_key(key: NewKey) -> ModelChoice:
        """Keep a key after the provider accepts it. It is never sent back, only its end."""
        api_key = key.api_key.strip()
        if problem := await check_key(key.provider, api_key):
            raise HTTPException(400, problem)
        saved = SavedKey(provider=key.provider, api_key=api_key)
        await save_key(sessions, saved)
        return describe(settings, saved)

    @app.post("/v1/model/check")
    async def check_own_key(key: NewKey) -> ModelChoice:
        """Tell visitors whether their own key works, and which model it gets. Nothing is kept."""
        if not takes_own_keys(settings):
            raise HTTPException(404, "Keys are saved with PUT /v1/model here.")
        api_key = key.api_key.strip()
        if problem := await check_key(key.provider, api_key):
            raise HTTPException(400, problem)
        return describe(settings, SavedKey(provider=key.provider, api_key=api_key))

    @app.delete("/v1/model", dependencies=[Depends(key_changes_only)])
    async def remove_model_key() -> ModelChoice:
        await forget_key(sessions)
        return describe(settings, None)

    @app.post("/v1/incidents/{incident_id}/investigate", status_code=202)
    async def investigate_again(incident_id: UUID, own: OwnKey) -> None:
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
        await request_investigation(incident_id, own)

    @app.get("/health")
    async def health() -> dict[str, str]:
        async with sessions() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app
