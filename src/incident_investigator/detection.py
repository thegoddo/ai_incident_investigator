"""Anomaly detection over fixed time windows of one service's logs.

Each window becomes a "harm" vector: how far log volume, error rate and latency moved
from the service's recent median, counting only harmful directions (getting faster is
not an incident). The anomaly score is the squared Mahalanobis distance of that vector
from the service's own history, so a metric that is normally steady needs a much smaller
move to stand out than one that is normally noisy.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from sklearn.covariance import LedoitWolf

from incident_investigator.schemas import Deviation

MIN_HISTORY = 30
THRESHOLD = 100.0  # Chosen with `evaluate --tune`.

METRICS = ("log_count", "error_rate", "p95_latency_ms")
# The smallest spread each metric is assumed to have, in the units of `vector()`.
# Without it, a perfectly steady baseline would turn tiny changes into huge scores.
MIN_SPREAD = np.array([0.15, 0.015, 0.15])
RIDGE = 0.01 * np.eye(len(METRICS))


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
def window_start(at: datetime, window_seconds: int) -> datetime:
    epoch = int(at.timestamp())
    return datetime.fromtimestamp(epoch - epoch % window_seconds, UTC)


def z_scores(history: list[WindowStats], windows: list[WindowStats]) -> np.ndarray:
    past = np.array([w.vector() for w in history])
    median = np.median(past, axis=0)
    spread = np.maximum(1.4826 * np.median(np.abs(past - median), axis=0), MIN_SPREAD)
    return (np.array([w.vector() for w in windows]) - median) / spread


def harm(z: np.ndarray) -> np.ndarray:
    """Losing or gaining traffic is harmful; fewer errors or lower latency is not."""
    return np.column_stack([np.abs(z[:, 0]), np.clip(z[:, 1:], 0, None)])


def anomaly_score(history: list[WindowStats], current: WindowStats) -> float:
    model = LedoitWolf().fit(harm(z_scores(history, history)))
    offset = harm(z_scores(history, [current]))[0] - model.location_
    return float(offset @ np.linalg.solve(model.covariance_ + RIDGE, offset))


def explain(history: list[WindowStats], current: WindowStats) -> list[Deviation]:
    """The metrics that moved by at least 3 spreads, or the one that moved the most."""
    z = z_scores(history, [current])
    size = harm(z)[0]
    return [
        Deviation(
            metric=metric,
            value=getattr(current, metric),
            baseline=float(np.median([getattr(w, metric) for w in history])),
            z_score=round(float(z[0, i]), 1),
        )
        for i, metric in enumerate(METRICS)
        if size[i] >= min(3.0, size.max())
    ]


def detect(history: list[WindowStats], current: WindowStats) -> Detection | None:
    if len(history) < MIN_HISTORY:
        return None
    score = anomaly_score(history, current)
    if score < THRESHOLD:
        return None
    return Detection(round(score, 1), explain(history, current))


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
