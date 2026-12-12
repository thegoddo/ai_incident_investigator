"""The dashboard: what the logs looked like over a time range, live or from one uploaded file."""

from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, and_, func, select, text

from incident_investigator.db import Incident, Log, Sessions
from incident_investigator.evidence import ERRORS, to_event
from incident_investigator.schemas import Level, LogEvent

RANGES = {
    "1h": timedelta(hours=1),
    "6h": timedelta(hours=6),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
}
Range = Literal["1h", "6h", "24h", "7d"]

# About this many bars on the volume chart, whatever the range, each a round length of time.
BARS = 90
BUCKETS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 86400)
RECENT = 100
PATTERNS = 8


class Totals(BaseModel):
    logs: int
    errors: int
    warnings: int


class Bar(BaseModel):
    at: datetime
    count: int
    errors: int
    warnings: int


class ServiceLoad(BaseModel):
    service: str
    count: int
    errors: int
    p95_latency_ms: float | None


class Pattern(BaseModel):
    """One kind of error message, with its variable parts as <*>."""

    template: str
    service: str
    count: int
    last_seen: datetime
    example: str


class Marker(BaseModel):
    """An incident, to be marked on the volume chart."""

    id: UUID
    started_at: datetime
    last_seen_at: datetime
    service: str
    services: list[str]
    status: Literal["investigating", "investigated"]


class Overview(BaseModel):
    source: Literal["live", "upload"]
    upload_name: str | None
    start: datetime
    end: datetime
    bucket_seconds: int
    totals: Totals
    previous: Totals | None  # The same length of time just before, for live traffic.
    last_log_at: datetime | None
    services_reporting: int
    open_incidents: int
    volume: list[Bar]
    levels: dict[str, int]
    services: list[ServiceLoad]
    patterns: list[Pattern]
    recent: list[LogEvent]
    incidents: list[Marker]


def marker(incident: Incident) -> Marker:
    blamed = (incident.report or {}).get("root_cause_service")
    return Marker(
        id=incident.id,
        started_at=incident.started_at,
        last_seen_at=incident.last_seen_at,
        service=blamed or incident.services[0],
        services=incident.services,
        status=(
            "investigated"
            if incident.investigated_revision >= incident.revision
            else "investigating"
        ),
    )


async def totals(session, where: ColumnElement[bool]) -> Totals:
    row = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(Log.level.in_(ERRORS)),
                func.count().filter(Log.level == Level.WARNING),
            ).where(where)
        )
    ).one()
    return Totals(logs=row[0], errors=row[1], warnings=row[2])


async def overview(
    sessions: Sessions, span: timedelta | None = None, upload: Incident | None = None
) -> Overview:
    """Live traffic over the last `span`, or the whole of one uploaded file."""
    own = Log.upload_id == (upload.id if upload else None)
    async with sessions() as session:
        if upload:
            start, end = (
                await session.execute(
                    select(func.min(Log.timestamp), func.max(Log.timestamp)).where(own)
                )
            ).one()
            end = end or upload.last_seen_at
            start = start or upload.started_at
        else:
            end = datetime.now(UTC)
            start = end - (span or RANGES["24h"])

        length = max((end - start).total_seconds(), 1)
        seconds = next((s for s in BUCKETS if s >= length / BARS), BUCKETS[-1])
        # Bars start on a round time, so their edges line up with the clock.
        first = datetime.fromtimestamp(start.timestamp() // seconds * seconds, UTC)
        count = int((end - first).total_seconds() // seconds) + 1
        during = and_(own, Log.timestamp >= first, Log.timestamp <= end)

        bucket = func.floor(func.extract("epoch", Log.timestamp - first) / seconds)
        bars = [
            Bar(at=first + timedelta(seconds=i * seconds), count=0, errors=0, warnings=0)
            for i in range(count)
        ]
        for row in await session.execute(
            select(
                bucket.label("bucket"),
                func.count(),
                func.count().filter(Log.level.in_(ERRORS)),
                func.count().filter(Log.level == Level.WARNING),
            )
            .where(during)
            .group_by(text("bucket"))
        ):
            if 0 <= row[0] < count:
                bars[int(row[0])] = bars[int(row[0])].model_copy(
                    update={"count": row[1], "errors": row[2], "warnings": row[3]}
                )

        by_level = select(Log.level, func.count()).where(during).group_by(Log.level)
        levels = dict((await session.execute(by_level)).all())

        services = [
            ServiceLoad(service=row[0], count=row[1], errors=row[2], p95_latency_ms=row[3])
            for row in await session.execute(
                select(
                    Log.service,
                    func.count(),
                    func.count().filter(Log.level.in_(ERRORS)),
                    func.percentile_cont(0.95).within_group(Log.latency_ms),
                )
                .where(during)
                .group_by(Log.service)
                .order_by(func.count().desc())
            )
        ]

        patterns = [
            Pattern(template=row[0], service=row[1], count=row[2], last_seen=row[3], example=row[4])
            for row in await session.execute(
                select(
                    Log.template,
                    Log.service,
                    func.count(),
                    func.max(Log.timestamp),
                    func.max(Log.message),
                )
                .where(during, Log.level.in_(ERRORS))
                .group_by(Log.template, Log.service)
                .order_by(func.count().desc())
                .limit(PATTERNS)
            )
        ]

        recent = [
            to_event(log)
            for log in await session.scalars(
                select(Log).where(during).order_by(Log.timestamp.desc()).limit(RECENT)
            )
        ]

        if upload:
            incidents = [upload] if upload.services else []
            previous = None
            last_log_at = end
        else:
            incidents = list(
                await session.scalars(
                    select(Incident)
                    .where(
                        Incident.upload_name.is_(None),
                        Incident.last_seen_at >= first,
                        Incident.started_at <= end,
                    )
                    .order_by(Incident.started_at)
                )
            )
            previous = await totals(
                session, and_(own, Log.timestamp >= first - (end - first), Log.timestamp < first)
            )
            last_log_at = await session.scalar(select(func.max(Log.timestamp)).where(own))

        markers = [marker(incident) for incident in incidents]
        return Overview(
            source="upload" if upload else "live",
            upload_name=upload.upload_name if upload else None,
            start=first,
            end=end,
            bucket_seconds=seconds,
            totals=await totals(session, during),
            previous=previous,
            last_log_at=last_log_at,
            services_reporting=len(services),
            open_incidents=sum(m.status == "investigating" for m in markers),
            volume=bars,
            levels=levels,
            services=services,
            patterns=patterns,
            recent=recent,
            incidents=markers,
        )
