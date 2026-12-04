from datetime import UTC, datetime, timedelta

import pytest

from incident_investigator.root_cause import rank_suspects, to_template
from incident_investigator.schemas import Deviation, Level, LogEvent

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def log(service, ms, trace, message="boom", level=Level.ERROR):
    return LogEvent(
        timestamp=T0 + timedelta(milliseconds=ms),
        service=service,
        level=level,
        message=message,
        trace_id=trace,
    )


def deviation(metric, value=1.0, z=10.0):
    return Deviation(metric=metric, value=value, baseline=1, z_score=z)


@pytest.mark.parametrize(
    ("message", "template"),
    [
        ("charge 1234 failed in 5.2s", "charge <*> failed in <*>s"),
        ("user 7c9e6679-7425-40de-944b-e07fc1f90ae7 missing", "user <*> missing"),
        ("KeyError: 'price_v2'", "KeyError: 'price_v2'"),
    ],
)
def test_templates_group_messages_that_differ_only_in_values(message, template):
    assert to_template(message) == template


def test_service_that_fails_first_in_a_trace_is_the_suspect():
    logs = [log("gateway", 30, "a"), log("payments", 10, "a"), log("checkout", 20, "a")]
    anomalies = {s: [deviation("error_rate")] for s in ("gateway", "payments", "checkout")}
    assert rank_suspects(logs, anomalies)[0].service == "payments"


def test_silent_service_named_by_its_caller_is_the_suspect():
    logs = [log("checkout", 10, "a", "call to payments failed"), log("gateway", 20, "a")]
    anomalies = {
        "checkout": [deviation("error_rate")],
        "payments": [deviation("log_count", value=0, z=-30)],
    }
    assert rank_suspects(logs, anomalies)[0].service == "payments"


def test_without_errors_the_biggest_slowdown_is_the_suspect():
    logs = [log("gateway", 10, "a", level=Level.INFO)]
    anomalies = {
        "gateway": [deviation("p95_latency_ms", z=9)],
        "orders-db": [deviation("p95_latency_ms", z=22)],
    }
    assert rank_suspects(logs, anomalies)[0].service == "orders-db"


def test_stray_errors_do_not_hide_a_slowdown():
    logs = [log("email", 10, "a", "invalid payload")]
    anomalies = {"orders-db": [deviation("p95_latency_ms", z=22)]}
    assert rank_suspects(logs, anomalies)[0].service == "orders-db"


def test_without_traces_the_highest_error_rate_is_a_weak_suspect():
    anomalies = {
        "api": [deviation("error_rate", value=0.1)],
        "cache": [deviation("error_rate", value=0.9)],
    }
    suspect = rank_suspects([], anomalies)[0]
    assert suspect.service == "cache"
    assert suspect.score <= 0.5
