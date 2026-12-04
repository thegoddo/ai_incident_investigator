from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from incident_investigator.db import AnomalyRow, Incident, Log
from incident_investigator.schemas import Anomaly, LogEvent
from incident_investigator.store import record_anomaly, save_logs

pytestmark = pytest.mark.integration

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def anomaly(service, after=0, related=()):
    start = T0 + timedelta(seconds=after)
    return Anomaly(
        id=uuid4(),
        service=service,
        window_start=start,
        window_end=start + timedelta(seconds=10),
        score=200,
        deviations=[],
        related_services=list(related),
    )


async def count(sessions, table):
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(table))


async def test_redelivered_logs_are_stored_once(sessions):
    log = LogEvent(timestamp=T0, service="api", message="charge 42 failed")
    await save_logs(sessions, [log])
    await save_logs(sessions, [log])
    async with sessions() as session:
        rows = (await session.scalars(select(Log))).all()
    assert [(r.id, r.template) for r in rows] == [(log.id, "charge <*> failed")]


async def test_related_anomalies_form_one_incident(sessions):
    first = await record_anomaly(sessions, anomaly("payments"))
    second = await record_anomaly(sessions, anomaly("checkout", 10, ["payments"]))
    assert first.id == second.id
    assert set(second.services) == {"payments", "checkout"}
    assert second.last_seen_at == T0 + timedelta(seconds=20)


async def test_unrelated_anomalies_form_separate_incidents(sessions):
    first = await record_anomaly(sessions, anomaly("payments"))
    second = await record_anomaly(sessions, anomaly("email"))
    assert first.id != second.id


async def test_only_spreading_to_a_new_service_raises_the_revision(sessions):
    assert (await record_anomaly(sessions, anomaly("payments"))).revision == 1
    assert (await record_anomaly(sessions, anomaly("payments", 10))).revision == 1
    assert (await record_anomaly(sessions, anomaly("checkout", 10, ["payments"]))).revision == 2


async def test_a_redelivered_anomaly_changes_nothing(sessions):
    same = anomaly("payments")
    first = await record_anomaly(sessions, same)
    again = await record_anomaly(sessions, same)
    assert (again.id, again.revision) == (first.id, 1)
    assert await count(sessions, Incident) == 1
    assert await count(sessions, AnomalyRow) == 1


async def test_nul_bytes_do_not_break_storage(sessions):
    await save_logs(sessions, [LogEvent(timestamp=T0, service="api", message="bad\x00byte")])
    assert await count(sessions, Log) == 1
