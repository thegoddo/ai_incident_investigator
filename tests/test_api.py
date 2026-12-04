import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from incident_investigator.api import create_app
from incident_investigator.schemas import Anomaly, Deviation, LogEvent
from incident_investigator.store import record_anomaly

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


@pytest.fixture
async def client(settings, sessions):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


def log(**changes):
    return {"timestamp": NOW.isoformat(), "service": "api", "message": "hello"} | changes


async def test_logs_are_published_to_kafka(client, bus):
    response = await client.post("/v1/logs", json={"logs": [log(), log()]})
    assert (response.status_code, response.json()) == (202, {"accepted": 2})

    received, done = [], asyncio.Event()

    async def handler(messages):
        received.extend(messages)
        if len(received) == 2:
            done.set()

    consumer = asyncio.create_task(bus.consume("logs", "test", LogEvent, handler))
    await asyncio.wait_for(done.wait(), 20)
    consumer.cancel()
    assert [m.message for m in received] == ["hello", "hello"]


@pytest.mark.parametrize(
    "logs",
    [[], [log(level="LOUD")], [log(timestamp=(NOW + timedelta(hours=1)).isoformat())]],
    ids=["empty", "unknown level", "from the future"],
)
async def test_invalid_logs_are_rejected(client, logs):
    assert (await client.post("/v1/logs", json={"logs": logs})).status_code == 422


async def test_incidents_can_be_listed_and_read(client, sessions):
    incident = await record_anomaly(
        sessions,
        Anomaly(
            id=uuid4(),
            service="payments",
            window_start=NOW,
            window_end=NOW + timedelta(seconds=10),
            score=300,
            deviations=[Deviation(metric="error_rate", value=0.5, baseline=0, z_score=30)],
        ),
    )
    listed = (await client.get("/v1/incidents")).json()
    assert [(i["id"], i["status"]) for i in listed] == [(str(incident.id), "investigating")]

    detail = (await client.get(f"/v1/incidents/{incident.id}")).json()
    assert detail["anomalies"][0]["deviations"][0]["metric"] == "error_rate"


async def test_unknown_incident_is_not_found(client):
    assert (await client.get(f"/v1/incidents/{uuid4()}")).status_code == 404
