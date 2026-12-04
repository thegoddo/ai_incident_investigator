from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

from incident_investigator.db import Incident
from incident_investigator.evidence import Evidence
from incident_investigator.investigator import investigate, run_investigation
from incident_investigator.schemas import Anomaly, Deviation, Level, LogEvent
from incident_investigator.store import record_anomaly, save_logs

pytestmark = pytest.mark.integration

T0 = datetime(2026, 1, 1, tzinfo=UTC)


class ScriptedModel:
    """Stands in for Claude: plays back replies and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.received = []

    def bind_tools(self, tools, **kwargs):
        return self

    async def ainvoke(self, messages, **kwargs):
        self.received.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def call(name, **args):
    return AIMessage("", tool_calls=[{"id": uuid4().hex, "name": name, "args": args}])


def report(log_id, **changes):
    fields = {
        "summary": "Checkout fails because payments is down.",
        "root_cause_service": "payments",
        "root_cause": "The card provider returns HTTP 503.",
        "confidence": "high",
        "evidence": [{"log_id": str(log_id), "shows": "The provider failed first."}],
        "next_steps": ["Switch to the backup provider."],
    }
    return call("submit_report", **(fields | changes))


def error(service, ms, message):
    return LogEvent(
        timestamp=T0 + timedelta(milliseconds=ms),
        service=service,
        level=Level.ERROR,
        message=message,
        trace_id="t1",
    )


@pytest.fixture
async def outage(sessions):
    cause = error("payments", 10, "provider returned HTTP 503 for charge 77")
    await save_logs(sessions, [cause, error("checkout", 20, "call to payments failed")])
    for service, related in (("payments", []), ("checkout", ["payments"])):
        incident = await record_anomaly(
            sessions,
            Anomaly(
                id=uuid4(),
                service=service,
                window_start=T0,
                window_end=T0 + timedelta(seconds=10),
                score=900,
                deviations=[Deviation(metric="error_rate", value=0.6, baseline=0, z_score=40)],
                related_services=related,
            ),
        )
    return incident, cause


async def test_agent_uses_tools_then_reports(sessions, outage):
    incident, cause = outage
    model = ScriptedModel(call("top_errors"), report(cause.id))
    result = await investigate(Evidence(sessions, incident), model)
    assert result.method == "agent"
    assert result.root_cause_service == "payments"
    assert "provider returned HTTP <*>" in model.received[1][-1].content


async def test_agent_must_correct_invented_evidence(sessions, outage):
    incident, cause = outage
    fake = uuid4()
    model = ScriptedModel(report(fake), report(cause.id))
    result = await investigate(Evidence(sessions, incident), model)
    assert str(fake) in model.received[1][-1].content
    assert [e.log_id for e in result.evidence] == [cause.id]


async def test_agent_is_reminded_to_submit_its_report(sessions, outage):
    incident, cause = outage
    model = ScriptedModel(AIMessage("I think payments is down."), report(cause.id))
    assert (await investigate(Evidence(sessions, incident), model)).method == "agent"


@pytest.mark.parametrize(
    "replies",
    [
        [RuntimeError("API is down")],
        [AIMessage("", response_metadata={"stop_reason": "refusal"})],
        [call("top_errors") for _ in range(50)],
    ],
    ids=["api error", "refusal", "never finishes"],
)
async def test_statistics_take_over_when_the_agent_cannot_finish(sessions, outage, replies):
    incident, cause = outage
    result = await investigate(Evidence(sessions, incident), ScriptedModel(*replies))
    assert result.method == "statistical"
    assert result.root_cause_service == "payments"
    assert result.evidence[0].log_id == cause.id


async def test_an_incident_is_investigated_once_per_revision(sessions, outage, settings):
    incident, _ = outage
    now = settings.model_copy(update={"settle_seconds": 0})
    assert await run_investigation(sessions, now, incident.id, None)
    assert not await run_investigation(sessions, now, incident.id, None)
    async with sessions() as session:
        saved = await session.get_one(Incident, incident.id)
    assert saved.report["root_cause_service"] == "payments"
    assert saved.investigated_revision == saved.revision


async def test_statistical_report_cites_errors_that_surged_not_background_noise(sessions, outage):
    incident, cause = outage
    noise = [error("payments", 1, "request 5 rejected")]
    noise += [error("payments", -5000 - i, f"request {i} rejected") for i in range(3)]
    await save_logs(sessions, noise)
    result = await investigate(Evidence(sessions, incident), None)
    assert [e.log_id for e in result.evidence] == [cause.id]
    assert "provider returned HTTP" in result.root_cause


async def test_signals_show_each_service_over_time_including_silence(sessions, outage):
    incident, _ = outage
    healthy = [
        LogEvent(
            timestamp=T0 + timedelta(seconds=s), service="payments", message="ok", latency_ms=50
        )
        for s in (-20, 4, 12)
    ]
    await save_logs(sessions, healthy)
    signals = await Evidence(sessions, incident).signals()
    at = int((T0 - signals.start).total_seconds() // signals.bucket_seconds)
    payments, checkout = signals.services["payments"], signals.services["checkout"]
    assert (payments[at].count, payments[at].errors) == (1, 1)
    assert payments[0].p95_latency_ms == 50
    assert (checkout[at].errors, checkout[at + 2].count) == (1, 0)
    assert len(payments) == len(checkout)


async def test_signals_stop_where_the_logs_stop(sessions, outage):
    incident, _ = outage
    await save_logs(
        sessions, [LogEvent(timestamp=T0 + timedelta(seconds=7), service="cron", message="x")]
    )
    signals = await Evidence(sessions, incident).signals()
    end = signals.start + timedelta(
        seconds=signals.bucket_seconds * len(signals.services["payments"])
    )
    assert end <= T0 + timedelta(seconds=7)


async def test_citations_come_with_the_request_they_belong_to(sessions, outage):
    incident, cause = outage
    incident.report = {"evidence": [{"log_id": str(cause.id), "shows": "It failed first."}]}
    [cited] = await Evidence(sessions, incident).citations()
    assert cited.log.message == cause.message
    assert [log.service for log in cited.request] == ["payments", "checkout"]


async def test_a_slowdown_is_shown_by_its_slowest_requests_not_by_a_stray_error(sessions):
    slow = [
        LogEvent(
            timestamp=T0 + timedelta(seconds=s), service="orders-db", message="ok", latency_ms=ms
        )
        for s, ms in ((1, 20), (2, 900), (3, 700), (4, 800))
    ]
    await save_logs(sessions, [*slow, error("orders-db", 10, "request 5 rejected")])
    incident = await record_anomaly(
        sessions,
        Anomaly(
            id=uuid4(),
            service="orders-db",
            window_start=T0,
            window_end=T0 + timedelta(seconds=10),
            score=900,
            deviations=[Deviation(metric="p95_latency_ms", value=900, baseline=20, z_score=25)],
        ),
    )
    result = await investigate(Evidence(sessions, incident), None)
    assert [e.shows for e in result.evidence] == ["Took 900 ms", "Took 800 ms", "Took 700 ms"]
    assert "rejected" not in result.root_cause
