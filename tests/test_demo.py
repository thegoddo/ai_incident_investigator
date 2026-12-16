"""The public demo: uploads only, with PostgreSQL but no Kafka, Redis or workers."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from opentelemetry import trace
from pydantic import SecretStr
from sqlalchemy import func, select, update

from incident_investigator import __main__ as cli
from incident_investigator import api, local
from incident_investigator.api import create_app
from incident_investigator.db import AnomalyRow, Incident, Log, Setting
from incident_investigator.simulator import Fault, simulate
from incident_investigator.store import record_anomaly, save_logs
from incident_investigator.telemetry import setup_tracing
from incident_investigator.uploads import create_incident, delete_uploads, find_anomalies

ERROR = "2026-12-04 10:00:00 ERROR [payments] card declined"


@pytest.fixture
def demo(settings):
    nowhere = "127.0.0.1:1"
    return settings.model_copy(
        update={
            "live": False,
            "allow_key_changes": False,
            "kafka_bootstrap": nowhere,
            "redis_url": f"redis://{nowhere}/0",
        }
    )


@pytest.fixture
async def client(demo, sessions):
    app = create_app(demo)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


async def finished(client, incident_id):
    async with asyncio.timeout(20):
        while True:
            incident = (await client.get(f"/v1/incidents/{incident_id}")).json()
            if incident["status"] == "investigated":
                return incident
            await asyncio.sleep(0.05)


async def count(sessions, table):
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(table))


def test_an_empty_endpoint_turns_tracing_off(demo, monkeypatch):
    monkeypatch.setattr(trace, "set_tracer_provider", lambda _: pytest.fail("tracing is on"))
    setup_tracing(demo.model_copy(update={"otlp_endpoint": ""}), "test")


@pytest.mark.integration
async def test_an_upload_is_investigated_without_kafka(client):
    assert (await client.get("/v1/mode")).json() == {"live": False}
    upload = (await client.post("/v1/uploads?name=a.log", content=ERROR)).json()
    incident = await finished(client, upload["incident_id"])
    assert incident["report"]["root_cause_service"] == "payments"

    again = await client.post(f"/v1/incidents/{incident['id']}/investigate")
    assert again.status_code == 202
    assert (await finished(client, incident["id"]))["report"] == incident["report"]


@pytest.mark.integration
async def test_the_upload_answers_before_the_investigation_ends(client, monkeypatch):
    gate = asyncio.Event()
    real = local.run_investigation

    async def slow(*args):
        await gate.wait()
        return await real(*args)

    monkeypatch.setattr(local, "run_investigation", slow)
    upload = (await client.post("/v1/uploads?name=a.log", content=ERROR)).json()
    incident = (await client.get(f"/v1/incidents/{upload['incident_id']}")).json()
    assert incident["status"] == "investigating"
    gate.set()
    await finished(client, upload["incident_id"])


@pytest.mark.integration
async def test_a_failed_investigation_is_logged_and_does_not_block_the_next(
    client, monkeypatch, caplog
):
    real = local.run_investigation

    failed = asyncio.Event()

    async def broken(*_):
        failed.set()
        raise RuntimeError("boom")

    monkeypatch.setattr(local, "run_investigation", broken)
    await client.post("/v1/uploads?name=a.log", content=ERROR)
    await asyncio.wait_for(failed.wait(), 10)
    monkeypatch.setattr(local, "run_investigation", real)
    upload = (await client.post("/v1/uploads?name=b.log", content=ERROR)).json()
    await finished(client, upload["incident_id"])
    assert "boom" in caplog.text


@pytest.mark.integration
async def test_a_restart_finishes_interrupted_investigations(demo, sessions, simulated):
    incident = await create_incident(sessions, "a.log", simulated)
    app = create_app(demo)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await finished(client, incident.id)


@pytest.mark.integration
async def test_live_logs_are_refused(client):
    log = {"timestamp": datetime.now(UTC).isoformat(), "service": "api", "message": "hello"}
    for logs in ([log], []):
        response = await client.post("/v1/logs", json={"logs": logs})
        assert response.status_code == 503
        assert "Upload a file instead" in response.json()["detail"]


@pytest.mark.integration
async def test_visitors_cannot_touch_the_key(demo, sessions):
    demo = demo.model_copy(update={"gemini_api_key": SecretStr("owner-key-1234")})
    transport = httpx.ASGITransport(create_app(demo))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        key = {"provider": "gemini", "api_key": "someone-elses-key"}
        assert (await client.put("/v1/model", json=key)).status_code == 403
        assert (await client.delete("/v1/model")).status_code == 403
        model = await client.get("/v1/model")
    assert model.json()["provider"] == "gemini"
    assert model.json()["can_change"] is False
    assert "1234" not in model.text


@pytest.mark.integration
async def test_init_loads_one_investigated_sample_without_kafka(demo, sessions):
    await cli.initialise(demo)
    await cli.initialise(demo)
    async with sessions() as session:
        [incident] = await session.scalars(select(Incident))
    assert incident.upload_name == "sample.log"
    assert incident.report["root_cause_service"] == "payments"


@pytest.fixture
def simulated():
    start = datetime(2025, 3, 1, tzinfo=UTC)
    fault = Fault("errors", "payments", start + timedelta(seconds=500), start + timedelta(hours=1))
    return simulate(start, seconds=560, seed=1, fault=fault)


@pytest.mark.integration
async def test_cleanup_deletes_only_old_uploads(sessions, simulated):
    def fresh_ids():
        return [log.model_copy(update={"id": uuid4()}) for log in simulated]

    old = await create_incident(sessions, "old.log", simulated)
    new = await create_incident(sessions, "new.log", fresh_ids())
    live_logs = fresh_ids()
    await save_logs(sessions, live_logs)
    live = await record_anomaly(sessions, find_anomalies(live_logs)[0])
    long_ago = datetime.now(UTC) - timedelta(days=8)
    async with sessions.begin() as session:
        await session.execute(
            update(Incident).where(Incident.id.in_([old.id, live.id])).values(revised_at=long_ago)
        )

    assert await delete_uploads(sessions, datetime.now(UTC) - timedelta(days=7)) == 1

    async with sessions() as session:
        assert set(await session.scalars(select(Incident.id))) == {new.id, live.id}
        assert set(await session.scalars(select(AnomalyRow.incident_id))) == {new.id, live.id}
        assert set(await session.scalars(select(Log.upload_id).distinct())) == {new.id, None}
    assert await count(sessions, Log) == 2 * len(simulated)


@pytest.fixture
def models(monkeypatch):
    """Which key each investigation got, without calling a real model."""
    used = []
    monkeypatch.setattr(local, "build_model", lambda _, key: used.append(key))
    return used


@pytest.mark.integration
async def test_visitors_use_their_own_key_for_their_own_requests_only(client, sessions, models):
    assert (await client.get("/v1/model")).json()["own_key"] is True
    own = {"x-model-provider": "gemini", "x-model-key": "visitor-key-1"}

    mine = (await client.post("/v1/uploads?name=a.log", content=ERROR, headers=own)).json()
    await finished(client, mine["incident_id"])
    other = (await client.post("/v1/uploads?name=b.log", content=ERROR)).json()
    await finished(client, other["incident_id"])
    again = own | {"x-model-key": "visitor-key-2"}
    await client.post(f"/v1/incidents/{other['incident_id']}/investigate", headers=again)
    await finished(client, other["incident_id"])

    assert [key and key.api_key.get_secret_value() for key in models] == [
        "visitor-key-1",
        None,
        "visitor-key-2",
    ]
    assert await count(sessions, Setting) == 0
    assert "visitor-key" not in (await client.get(f"/v1/incidents/{mine['incident_id']}")).text


@pytest.mark.integration
async def test_a_visitors_key_is_checked_but_not_kept(client, sessions, monkeypatch):
    async def check(_, key):
        return None if key == "good-key-1" else "Google did not accept this key."

    monkeypatch.setattr(api, "check_key", check)
    good, bad = [
        await client.post("/v1/model/check", json={"provider": "gemini", "api_key": key})
        for key in ("good-key-1", "bad-key-1")
    ]
    assert (good.status_code, good.json()["provider"]) == (200, "gemini")
    assert (bad.status_code, bad.json()["detail"]) == (400, "Google did not accept this key.")
    assert await count(sessions, Setting) == 0


@pytest.mark.integration
async def test_one_slow_investigation_does_not_hold_up_the_others(client, monkeypatch):
    gate, real, runs = asyncio.Event(), local.run_investigation, []

    async def slow_at_first(*args):
        runs.append(args[2])
        if len(runs) == 1:
            await gate.wait()
        return await real(*args)

    monkeypatch.setattr(local, "run_investigation", slow_at_first)
    slow = (await client.post("/v1/uploads?name=a.log", content=ERROR)).json()["incident_id"]
    quick = (await client.post("/v1/uploads?name=b.log", content=ERROR)).json()["incident_id"]
    await finished(client, quick)
    assert (await client.get(f"/v1/incidents/{slow}")).json()["status"] == "investigating"
    gate.set()
    await finished(client, slow)


@pytest.mark.integration
async def test_the_live_app_ignores_keys_in_requests(demo, sessions):
    live = demo.model_copy(update={"live": True, "allow_key_changes": True})
    transport = httpx.ASGITransport(create_app(live))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/v1/model")).json()["own_key"] is False
        key = {"provider": "gemini", "api_key": "visitor-key"}
        assert (await client.post("/v1/model/check", json=key)).status_code == 404
