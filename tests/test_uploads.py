from datetime import UTC, datetime, timedelta

import pytest

from incident_investigator.evidence import Evidence
from incident_investigator.investigator import investigate
from incident_investigator.schemas import Level
from incident_investigator.simulator import Fault, simulate
from incident_investigator.store import record_anomaly, save_logs
from incident_investigator.uploads import create_incident, find_anomalies

START = datetime(2025, 3, 1, tzinfo=UTC)
FAULT = Fault("errors", "payments", START + timedelta(seconds=500), START + timedelta(hours=1))


def test_the_fault_is_found_in_a_file():
    found = find_anomalies(simulate(START, seconds=560, seed=1, fault=FAULT))
    assert {a.service for a in found} == {"payments", "checkout", "gateway"}


@pytest.mark.integration
async def test_an_upload_becomes_an_incident_with_a_root_cause(sessions):
    logs = simulate(START, seconds=560, seed=1, fault=FAULT)
    incident = await create_incident(sessions, "shop.log", logs)
    assert incident.upload_name == "shop.log"
    report = await investigate(Evidence(sessions, incident), None)
    assert report.root_cause_service == "payments"


@pytest.mark.integration
async def test_a_short_file_without_traces_is_still_explained(sessions):
    logs = simulate(START, seconds=3, seed=1, fault=Fault("errors", "cache", START, START))
    logs = [x.model_copy(update={"trace_id": None}) for x in logs]
    for log in logs[:4]:
        log.level, log.service, log.message = Level.ERROR, "cache", "out of memory"
    incident = await create_incident(sessions, "short.log", logs)
    report = await investigate(Evidence(sessions, incident), None)
    assert (report.root_cause_service, report.confidence) == ("cache", "low")
    assert report.evidence[0].shows == "out of memory"


@pytest.mark.integration
async def test_a_healthy_file_is_not_an_incident(sessions):
    healthy = [x for x in simulate(START, seconds=30, seed=1) if not x.is_error]
    assert await create_incident(sessions, "fine.log", healthy) is None


@pytest.mark.integration
async def test_uploads_and_live_logs_do_not_mix(sessions):
    logs = simulate(START, seconds=560, seed=1, fault=FAULT)
    uploaded = await create_incident(sessions, "shop.log", logs)
    live = simulate(START, seconds=560, seed=2)
    await save_logs(sessions, live)

    async def ids(incident):
        return {x.id for x in await Evidence(sessions, incident).search_logs()}

    assert await ids(uploaded) and not await ids(uploaded) & {x.id for x in live}

    anomaly = find_anomalies(logs)[0]
    assert (await record_anomaly(sessions, anomaly)).id != uploaded.id
