import random
from datetime import UTC, datetime

from incident_investigator.detection import (
    Observation,
    WindowStats,
    detect,
    neighbours,
    window_start,
)


def normal_window(rng):
    return WindowStats(
        log_count=rng.randint(85, 115),
        error_rate=rng.choice([0, 0, 0.01]),
        p95_latency_ms=rng.uniform(45, 60),
    )


def baseline(n=40):
    rng = random.Random(7)
    return [normal_window(rng) for _ in range(n)]


def metrics(result):
    return {d.metric for d in result.deviations}


def test_window_start_floors_to_the_window():
    at = datetime(2026, 1, 1, 10, 0, 17, 500, tzinfo=UTC)
    assert window_start(at, 10) == datetime(2026, 1, 1, 10, 0, 10, tzinfo=UTC)


def test_stats_from_observations():
    obs = [Observation(is_error=i < 5, latency_ms=float(i)) for i in range(100)]
    stats = WindowStats.from_observations(obs)
    assert stats.log_count == 100
    assert stats.error_rate == 0.05
    assert 93 <= stats.p95_latency_ms <= 95


def test_stats_of_a_silent_window_are_zero():
    assert WindowStats.from_observations([]) == WindowStats(0, 0.0, 0.0)


def test_normal_window_is_not_an_anomaly():
    assert detect(baseline(), WindowStats(100, 0.0, 52.0)) is None


def test_error_burst_is_explained_by_error_rate():
    assert metrics(detect(baseline(), WindowStats(100, 0.4, 52.0))) == {"error_rate"}


def test_slow_window_is_explained_by_latency():
    assert metrics(detect(baseline(), WindowStats(100, 0.0, 900.0))) == {"p95_latency_ms"}


def test_silent_service_is_explained_by_log_count_only():
    assert metrics(detect(baseline(), WindowStats(0, 0.0, 0.0))) == {"log_count"}


def test_getting_faster_is_not_an_anomaly():
    assert detect(baseline(), WindowStats(100, 0.0, 10.0)) is None


def test_no_verdict_until_there_is_enough_history():
    assert detect(baseline(10), WindowStats(100, 0.9, 5000.0)) is None


def test_neighbours_are_services_that_share_a_trace():
    window = {
        "gateway": [Observation(trace_id="a"), Observation(trace_id="b")],
        "payments": [Observation(trace_id="a")],
        "email": [Observation(trace_id="z"), Observation(trace_id=None)],
        "cron": [Observation(trace_id=None)],
    }
    assert neighbours(window) == {
        "gateway": {"payments"},
        "payments": {"gateway"},
        "email": set(),
        "cron": set(),
    }
