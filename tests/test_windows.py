from datetime import UTC, datetime, timedelta

import pytest

from incident_investigator.schemas import LogEvent
from incident_investigator.simulator import Fault, simulate
from incident_investigator.windows import WindowStore

pytestmark = pytest.mark.integration

START = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def store(redis):
    return WindowStore(redis, window_seconds=10)


async def feed(store, logs, batch=500):
    found = []
    for i in range(0, len(logs), batch):
        await store.add(logs[i : i + batch])
        await store.close_due(collect_into(found))
    return found


def collect_into(found):
    async def publish(anomalies):
        found.extend(anomalies)

    return publish


def log(at, service="api"):
    return LogEvent(timestamp=START + timedelta(seconds=at), service=service, message="x")


async def test_healthy_traffic_raises_nothing(store):
    assert await feed(store, simulate(START, seconds=500, seed=1)) == []


async def test_a_fault_is_found_with_its_dependencies(store):
    at = START + timedelta(seconds=450)
    fault = Fault("errors", "payments", at, at + timedelta(seconds=100))
    found = await feed(store, simulate(START, seconds=500, seed=1, fault=fault))
    assert {a.service for a in found} == {"payments", "checkout", "gateway"}
    payments = next(a for a in found if a.service == "payments")
    assert payments.window_start == at
    assert "checkout" in payments.related_services


async def test_a_service_that_goes_silent_is_found(store):
    at = START + timedelta(seconds=450)
    fault = Fault("crash", "payments", at, at + timedelta(seconds=100))
    found = await feed(store, simulate(START, seconds=500, seed=1, fault=fault))
    assert "payments" in {a.service for a in found}


async def test_redelivered_logs_are_counted_once(store):
    logs = [log(10), log(11)]
    await store.add([log(0), *logs, log(20)])
    await store.add(logs)
    await store.add([log(26)])
    await store.close_due(collect_into([]))
    assert [w.log_count for w in await store.history("api")] == [2]


async def test_late_logs_do_not_reopen_a_closed_window(store):
    await store.add([log(0), log(10), log(26)])
    await store.close_due(collect_into([]))
    await store.add([log(11), log(36)])
    await store.close_due(collect_into([]))
    assert [w.log_count for w in await store.history("api")] == [1, 1]


async def test_anomalies_survive_a_failed_publish(store):
    at = START + timedelta(seconds=450)
    fault = Fault("errors", "payments", at, at + timedelta(seconds=100))
    logs = simulate(START, seconds=470, seed=1, fault=fault)
    assert await feed(store, [x for x in logs if x.timestamp < at]) == []

    async def broken(anomalies):
        raise ConnectionError("Kafka is down")

    await store.add([x for x in logs if x.timestamp >= at])
    with pytest.raises(ConnectionError):
        await store.close_due(broken)
    found = []
    await store.close_due(collect_into(found))
    assert "payments" in {a.service for a in found}


async def test_a_gap_with_no_logs_at_all_is_not_an_outage(store):
    healthy = simulate(START, seconds=450, seed=1)
    after_gap = simulate(START + timedelta(hours=8), seconds=60, seed=2)
    assert await feed(store, healthy + after_gap) == []
