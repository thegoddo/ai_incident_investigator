"""Read-only queries about one incident, shared by the agent and the statistical report."""

import math
from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import and_, func, select, text

from incident_investigator.db import AnomalyRow, Incident, Log, Sessions
from incident_investigator.root_cause import Suspect, rank_suspects
from incident_investigator.schemas import (
    CitedLog,
    Deviation,
    Level,
    LogEvent,
    Reading,
    Signals,
)

ERRORS = (Level.ERROR, Level.CRITICAL)
# Whole words that suggest a failure, even in a line logged as DEBUG or INFO. Settings such as
# maxthreadfailure=1 or loglevel=errors in a configuration dump do not match.
TROUBLE = r"\m(error|failed|failure|exception|timeout|timed out|refused|denied|rate limit)\M"
BUCKETS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600, 7200, 21600, 86400)  # seconds


def to_event(log: Log) -> LogEvent:
    return LogEvent.model_validate(log, from_attributes=True)


class Evidence:
    def __init__(self, sessions: Sessions, incident: Incident) -> None:
        self._sessions = sessions
        self.incident = incident
        self.start, self.end = incident.started_at, incident.last_seen_at
        # Logs from an uploaded file never mix with live ones or with other files.
        self._own = Log.upload_id == (incident.id if incident.upload_name else None)
        self._during = and_(self._own, Log.timestamp.between(self.start, self.end))

    async def anomalies(self) -> list[AnomalyRow]:
        async with self._sessions() as session:
            query = select(AnomalyRow).where(AnomalyRow.incident_id == self.incident.id)
            return list(await session.scalars(query.order_by(AnomalyRow.window_start)))

    async def suspects(self) -> list[Suspect]:
        deviations = defaultdict(list)
        for row in await self.anomalies():
            deviations[row.service] += [Deviation(**d) for d in row.deviations]
        # Errors of other services count only if they share a trace with this incident.
        affected = select(Log.trace_id).where(
            self._during, Log.level.in_(ERRORS), Log.service.in_(self.incident.services)
        )
        query = select(Log).where(
            self._during, Log.level.in_(ERRORS), Log.trace_id.in_(affected)
        )  # fmt: skip
        async with self._sessions() as session:
            rows = await session.scalars(query.order_by(Log.timestamp).limit(5000))
            logs = [to_event(row) for row in rows]
        return rank_suspects(logs, deviations)

    async def top_errors(self, service: str | None = None) -> list[dict]:
        """Error patterns, with how often each occurred in an equally long period before."""
        earlier = self.start - (self.end - self.start)
        before = and_(self._own, Log.timestamp >= earlier, Log.timestamp < self.start)
        during = func.count().filter(self._during)
        query = (
            select(
                Log.service,
                Log.template,
                during.label("count"),
                func.count().filter(before).label("count_before_incident"),
                func.min(Log.timestamp).filter(self._during).label("first_seen"),
            )
            .where(Log.level.in_(ERRORS), self._during | before)
            .group_by(Log.service, Log.template)
            .having(during > 0)
            .order_by(during.desc())
            .limit(20)
        )
        if service:
            query = query.where(Log.service == service)
        async with self._sessions() as session:
            return [dict(row) for row in (await session.execute(query)).mappings()]

    async def surging_errors(self, service: str | None = None) -> list[dict]:
        patterns = await self.top_errors(service)
        return [p for p in patterns if p["count"] > 2 * p["count_before_incident"]]

    async def examples(self, pattern: dict) -> list[Log]:
        query = select(Log).where(
            self._during,
            Log.level.in_(ERRORS),
            Log.service == pattern["service"],
            Log.template == pattern["template"],
        )
        async with self._sessions() as session:
            return list(await session.scalars(query.order_by(Log.timestamp).limit(3)))

    async def slowest_logs(self, service: str) -> list[Log]:
        query = select(Log).where(self._during, Log.service == service, Log.latency_ms.is_not(None))
        async with self._sessions() as session:
            return list(await session.scalars(query.order_by(Log.latency_ms.desc()).limit(3)))

    async def search_logs(
        self,
        service: str | None = None,
        contains: str | None = None,
        errors_only: bool = False,
        minutes_before: int = 0,
    ) -> list[Log]:
        since = self.start - timedelta(minutes=minutes_before)
        query = select(Log).where(self._own, Log.timestamp.between(since, self.end))
        if service:
            query = query.where(Log.service == service)
        if contains:
            query = query.where(Log.message.icontains(contains, autoescape=True))
        if errors_only:
            query = query.where(Log.level.in_(ERRORS))
        async with self._sessions() as session:
            return list(await session.scalars(query.order_by(Log.timestamp).limit(40)))

    async def trace(self, trace_id: str) -> list[Log]:
        query = select(Log).where(self._own, Log.trace_id == trace_id)
        query = query.order_by(Log.timestamp).limit(100)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def before(self, log: Log) -> list[Log]:
        """The log with the lines leading up to it."""
        query = select(Log).where(self._own, Log.timestamp <= log.timestamp)
        query = query.order_by(Log.timestamp.desc()).limit(8)
        async with self._sessions() as session:
            return list(await session.scalars(query))[::-1]

    async def mentions(self, limit: int = 8) -> tuple[int, list[LogEvent]]:
        """Lines below ERROR level whose words suggest something failed, earliest first."""
        words = Log.message.regexp_match(TROUBLE, flags="i")
        where = and_(self._during, Log.level.not_in(ERRORS), words)
        async with self._sessions() as session:
            count = await session.scalar(select(func.count()).where(where))
            rows = await session.scalars(
                select(Log).where(where).order_by(Log.timestamp).limit(limit)
            )
            return count or 0, [to_event(row) for row in rows]

    async def citations(self) -> list[CitedLog]:
        cited = []
        for item in (self.incident.report or {}).get("evidence", []):
            async with self._sessions() as session:
                log = await session.get(Log, UUID(item["log_id"]))
            if log:
                request = await (self.trace(log.trace_id) if log.trace_id else self.before(log))
                cited.append(
                    CitedLog(
                        shows=item["shows"],
                        log=to_event(log),
                        request=[to_event(r) for r in request],
                    )
                )
        return cited

    async def signals(self) -> Signals:
        """The affected services over time: the whole file, or from five minutes before."""
        span = self._own
        if not self.incident.upload_name:
            span &= Log.timestamp.between(
                self.start - timedelta(minutes=5), self.end + timedelta(seconds=20)
            )
        services = list(self.incident.services)
        blamed = (self.incident.report or {}).get("root_cause_service")
        if blamed and blamed not in services:
            services.append(blamed)

        async with self._sessions() as session:
            # Stop where the logs stop, or missing data would look like silent services.
            first, last = (
                await session.execute(
                    select(func.min(Log.timestamp), func.max(Log.timestamp)).where(span)
                )
            ).one()
            if first is None:
                return Signals(start=self.start, bucket_seconds=5, services={})
            first = first.replace(microsecond=0)
            length = (last - first).total_seconds()
            shortest = length / 100 if self.incident.upload_name else max(5, length / 100)
            seconds = next((s for s in BUCKETS if s >= shortest), math.ceil(shortest))
            buckets = int(length // seconds)
            if self.incident.upload_name:
                # A file often ends with the crash, so its last bucket must be a full one.
                buckets += 1
                first = last - timedelta(seconds=buckets * seconds, microseconds=-1)
            bucket = func.floor(func.extract("epoch", Log.timestamp - first) / seconds)
            rows = await session.execute(
                select(
                    Log.service,
                    bucket.label("bucket"),
                    func.count().label("count"),
                    func.count().filter(Log.level.in_(ERRORS)).label("errors"),
                    func.percentile_cont(0.95).within_group(Log.latency_ms).label("p95_latency_ms"),
                )
                .where(span, Log.service.in_(services))
                .group_by(Log.service, text("bucket"))
            )
            readings = {service: [Reading() for _ in range(buckets)] for service in services}
            for row in rows.mappings():
                if row["bucket"] < buckets:
                    readings[row["service"]][int(row["bucket"])] = Reading.model_validate(dict(row))
        return Signals(start=first, bucket_seconds=seconds, services=readings)

    async def missing_logs(self, ids: list[UUID]) -> list[UUID]:
        async with self._sessions() as session:
            found = set(await session.scalars(select(Log.id).where(self._own, Log.id.in_(ids))))
        return [i for i in ids if i not in found]
