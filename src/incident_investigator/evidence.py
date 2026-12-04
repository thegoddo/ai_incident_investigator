"""Read-only queries about one incident, shared by the agent and the statistical report."""

from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select

from incident_investigator.db import AnomalyRow, Incident, Log, Sessions
from incident_investigator.root_cause import Suspect, rank_suspects
from incident_investigator.schemas import Deviation, Level, LogEvent

ERRORS = (Level.ERROR, Level.CRITICAL)


class Evidence:
    def __init__(self, sessions: Sessions, incident: Incident) -> None:
        self._sessions = sessions
        self.incident = incident
        self.start, self.end = incident.started_at, incident.last_seen_at
        self._during = Log.timestamp.between(self.start, self.end)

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
            logs = [LogEvent.model_validate(row, from_attributes=True) for row in rows]
        return rank_suspects(logs, deviations)

    async def top_errors(self, service: str | None = None) -> list[dict]:
        """Error patterns, with how often each occurred in an equally long period before."""
        before = Log.timestamp.between(self.start - (self.end - self.start), self.start)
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

    async def search_logs(
        self,
        service: str | None = None,
        contains: str | None = None,
        errors_only: bool = False,
        minutes_before: int = 0,
    ) -> list[Log]:
        since = self.start - timedelta(minutes=minutes_before)
        query = select(Log).where(Log.timestamp.between(since, self.end))
        if service:
            query = query.where(Log.service == service)
        if contains:
            query = query.where(Log.message.icontains(contains, autoescape=True))
        if errors_only:
            query = query.where(Log.level.in_(ERRORS))
        async with self._sessions() as session:
            return list(await session.scalars(query.order_by(Log.timestamp).limit(40)))

    async def trace(self, trace_id: str) -> list[Log]:
        query = select(Log).where(Log.trace_id == trace_id).order_by(Log.timestamp).limit(100)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def missing_logs(self, ids: list[UUID]) -> list[UUID]:
        async with self._sessions() as session:
            found = set(await session.scalars(select(Log.id).where(Log.id.in_(ids))))
        return [i for i in ids if i not in found]
