from datetime import UTC, datetime, timedelta

from incident_investigator.simulator import Fault, simulate

START = datetime(2026, 1, 1, tzinfo=UTC)


def errors(logs, service):
    mine = [log for log in logs if log.service == service]
    return sum(log.is_error for log in mine) / len(mine)


def test_same_seed_gives_the_same_traffic():
    first = simulate(START, seconds=20, seed=1)
    second = simulate(START, seconds=20, seed=1)
    assert [(x.timestamp, x.message) for x in first] == [(x.timestamp, x.message) for x in second]


def test_logs_are_in_time_order():
    stamps = [log.timestamp for log in simulate(START, seconds=20, seed=1)]
    assert stamps == sorted(stamps)


def test_error_fault_reaches_callers_but_not_unrelated_services():
    fault = Fault("errors", "payments", START, START + timedelta(seconds=60))
    logs = simulate(START, seconds=60, seed=1, fault=fault)
    assert errors(logs, "payments") > 0.4
    assert errors(logs, "checkout") > 0.4
    assert errors(logs, "email-worker") < 0.05


def test_crashed_service_goes_silent_and_callers_fail():
    fault = Fault("crash", "payments", START, START + timedelta(seconds=90))
    logs = simulate(START, seconds=60, seed=1, fault=fault)
    assert not [log for log in logs if log.service == "payments"]
    assert errors(logs, "checkout") > 0.9


def test_a_caller_always_logs_after_the_service_it_called():
    finished = {}
    for log in simulate(START, seconds=20, seed=1):
        finished.setdefault(log.trace_id, {})[log.service] = log.timestamp
    orders = [t for t in finished.values() if "payments" in t]
    assert orders
    assert all(t["payments"] < t["checkout"] < t["gateway"] for t in orders)
