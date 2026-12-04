"""Anomaly detection over fixed time windows of one service's logs.

Two checks must agree before a window is reported:

1. A robust z-score says *which* metric left its normal range, and only counts
   harmful directions (a service getting faster is not an incident).
2. An Isolation Forest, trained on the service's own recent history, confirms the
   combination of metrics is unusual.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from sklearn.ensemble import IsolationForest

from incident_investigator.schemas import Deviation

MIN_HISTORY = 20
Z_THRESHOLD = 5.0


@dataclass(frozen=True)
class Observation:
    """The part of a log line the detector needs."""

    is_error: bool = False
    latency_ms: float | None = None
    trace_id: str | None = None


@dataclass(frozen=True)
class WindowStats:
    log_count: int
    error_rate: float
    p95_latency_ms: float

    @classmethod
    def from_observations(cls, observations: list[Observation]) -> "WindowStats":
        if not observations:
            return cls(0, 0.0, 0.0)
        latencies = [o.latency_ms for o in observations if o.latency_ms is not None]
        return cls(
            log_count=len(observations),
            error_rate=sum(o.is_error for o in observations) / len(observations),
            p95_latency_ms=float(np.percentile(latencies, 95)) if latencies else 0.0,
        )

    def vector(self) -> list[float]:
        # Counts and latencies are skewed, so compare them on a log scale.
        return [np.log1p(self.log_count), self.error_rate, np.log1p(self.p95_latency_ms)]


@dataclass(frozen=True)
class Detection:
    score: float
    deviations: list[Deviation]


# The smallest spread each metric is assumed to have, in the units of `vector()`.
# Without it, a perfectly steady baseline would turn tiny changes into huge z-scores.
METRICS = ("log_count", "error_rate", "p95_latency_ms")
MIN_SPREAD = np.array([0.15, 0.015, 0.15])


def window_start(at: datetime, window_seconds: int) -> datetime:
    epoch = int(at.timestamp())
    return datetime.fromtimestamp(epoch - epoch % window_seconds, UTC)


def find_deviations(history: list[WindowStats], current: WindowStats) -> list[Deviation]:
    past = np.array([w.vector() for w in history])
    median = np.median(past, axis=0)
    spread = np.maximum(1.4826 * np.median(np.abs(past - median), axis=0), MIN_SPREAD)
    z_scores = (np.array(current.vector()) - median) / spread

    deviations = []
    for metric, z in zip(METRICS, z_scores, strict=True):
        harmful = abs(z) if metric == "log_count" else z
        if harmful >= Z_THRESHOLD:
            deviations.append(
                Deviation(
                    metric=metric,
                    value=getattr(current, metric),
                    baseline=float(np.median([getattr(w, metric) for w in history])),
                    z_score=round(float(z), 1),
                )
            )
    return deviations


def isolation_score(history: list[WindowStats], current: WindowStats) -> float:
    """Positive means the forest considers the window an outlier."""
    forest = IsolationForest(n_estimators=50, random_state=0)
    forest.fit(np.array([w.vector() for w in history]))
    return -float(forest.decision_function(np.array([current.vector()]))[0])


def detect(history: list[WindowStats], current: WindowStats) -> Detection | None:
    if len(history) < MIN_HISTORY:
        return None
    deviations = find_deviations(history, current)
    if not deviations:
        return None  # Skips training a forest for the vast majority of windows.
    score = isolation_score(history, current)
    return Detection(round(score, 4), deviations) if score > 0 else None


def neighbours(window: dict[str, list[Observation]]) -> dict[str, set[str]]:
    """Learn which services depend on each other: they appear in the same traces."""
    services_by_trace: dict[str, set[str]] = defaultdict(set)
    for service, observations in window.items():
        for o in observations:
            if o.trace_id:
                services_by_trace[o.trace_id].add(service)

    result: dict[str, set[str]] = {service: set() for service in window}
    for services in services_by_trace.values():
        for service in services:
            result[service] |= services - {service}
    return result
