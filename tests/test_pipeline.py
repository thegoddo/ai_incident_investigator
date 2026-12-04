import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from incident_investigator.bus import LOGS
from incident_investigator.db import Incident
from incident_investigator.simulator import Fault, simulate
from incident_investigator.workers import WORKERS, run_workers

pytestmark = pytest.mark.integration


async def test_a_fault_in_the_logs_becomes_an_investigated_incident(settings, sessions, redis, bus):
    """The whole system, from raw logs to a root cause, over real infrastructure."""
    settings = settings.model_copy(update={"settle_seconds": 2})
    start = datetime.now(UTC) - timedelta(seconds=500)
    fault = Fault("errors", "payments", start + timedelta(seconds=440), datetime.now(UTC))
    await bus.create_topics()
    await bus.publish(LOGS, *simulate(start, seconds=500, seed=3, fault=fault))

    async def investigated():
        while True:
            async with sessions() as session:
                incidents = list(await session.scalars(select(Incident)))
            if incidents and all(i.investigated_revision == i.revision for i in incidents):
                return incidents
            await asyncio.sleep(0.5)

    workers = asyncio.create_task(run_workers(settings, list(WORKERS)))
    try:
        incidents = await asyncio.wait_for(investigated(), 90)
    finally:
        workers.cancel()
        await asyncio.gather(workers, return_exceptions=True)

    assert len(incidents) == 1
    assert incidents[0].report["root_cause_service"] == "payments"
    assert "card provider returned HTTP" in incidents[0].report["root_cause"]
