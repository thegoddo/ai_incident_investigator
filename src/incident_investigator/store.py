from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from incident_investigator.correlation import MAX_GAP, belongs_to
from incident_investigator.db import AnomalyRow, Incident, Log, Sessions
from incident_investigator.root_cause import to_template
from incident_investigator.schemas import Anomaly, LogEvent


async def save_logs(sessions: Sessions, logs: list[LogEvent]) -> None:
    rows = [{**log.model_dump(), "template": to_template(log.message)} for log in logs]
    async with sessions.begin() as session:
        await session.execute(insert(Log).on_conflict_do_nothing(), rows)


async def record_anomaly(sessions: Sessions, anomaly: Anomaly) -> Incident:
    """Attach the anomaly to the incident it belongs to, or open a new one."""
    async with sessions.begin() as session:
        known = await session.get(AnomalyRow, anomaly.id)
        if known:
            return await session.get_one(Incident, known.incident_id)

        recent = await session.scalars(
            select(Incident)
            .where(Incident.last_seen_at >= anomaly.window_start - MAX_GAP)
            .order_by(Incident.started_at)
        )
        incident = next(
            (i for i in recent if belongs_to(anomaly, set(i.services), i.last_seen_at)), None
        )
        now = datetime.now(UTC)
        if incident is None:
            incident = Incident(
                started_at=anomaly.window_start,
                last_seen_at=anomaly.window_end,
                services=[anomaly.service],
                revision=1,
                revised_at=now,
                investigated_revision=0,
            )
            session.add(incident)
            await session.flush()
        else:
            incident.started_at = min(incident.started_at, anomaly.window_start)
            incident.last_seen_at = max(incident.last_seen_at, anomaly.window_end)
            if anomaly.service not in incident.services:
                incident.services = [*incident.services, anomaly.service]
                incident.revision += 1
                incident.revised_at = now

        session.add(
            AnomalyRow(
                incident_id=incident.id,
                **anomaly.model_dump(mode="json", include={"deviations"}),
                **anomaly.model_dump(exclude={"deviations", "related_services"}),
            )
        )
        return incident
