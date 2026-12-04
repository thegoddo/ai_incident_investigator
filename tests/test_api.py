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


async def test_an_uploaded_file_opens_an_incident(client):
    text = "2026-12-04 10:00:00 ERROR [payments] card declined\nnot a log"
    response = await client.post("/v1/uploads?name=a.log", content=text)
    assert response.status_code == 201
    result = response.json()
    assert (result["logs"], result["skipped"]) == (1, 0)
    incident = (await client.get(f"/v1/incidents/{result['incident_id']}")).json()
    assert (incident["upload_name"], incident["services"]) == ("a.log", ["payments"])


async def test_an_unreadable_file_is_rejected_with_a_reason(client):
    response = await client.post("/v1/uploads?name=a.log", content="hello")
    assert response.status_code == 422
    assert "timestamp" in response.json()["detail"]


async def test_files_saved_by_powershell_are_readable(client):
    text = "2026-12-04 10:00:00 ERROR [payments] card declined"
    response = await client.post("/v1/uploads?name=a.log", content=text.encode("utf-16"))
    assert response.json()["logs"] == 1


async def test_pasted_logs_need_no_name(client):
    response = await client.post("/v1/uploads", content="2026-12-04 10:00:00 ERROR it broke")
    incident = (await client.get(f"/v1/incidents/{response.json()['incident_id']}")).json()
    assert (incident["upload_name"], incident["services"]) == ("pasted logs", ["app"])
