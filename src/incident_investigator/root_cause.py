"""Ranks which service most likely caused an incident, without using an LLM."""

import re
from collections import Counter
from dataclasses import dataclass

from incident_investigator.schemas import Deviation, LogEvent

# UUIDs, long hex ids, then standalone numbers. `price_v2` keeps its digit.
VARIABLE = re.compile(
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b[0-9a-f]{16,}\b|\b\d+(?:\.\d+)?", re.I
)


def to_template(message: str) -> str:
    return VARIABLE.sub("<*>", message)


@dataclass(frozen=True)
class Suspect:
    service: str
    score: float
    reason: str


def rank_suspects(logs: list[LogEvent], anomalies: dict[str, list[Deviation]]) -> list[Suspect]:
    """Most likely root cause first.

    Errors travel from a failing service up to its callers, so the first error in
    each trace votes for its service. A crashed service logs nothing, so when that
    first error names a service that went silent, the vote goes there instead.
    If nothing is failing, the service that slowed down the most is suspected.
    """
    failing = any(d.metric == "error_rate" for ds in anomalies.values() for d in ds)
    silent = {
        s for s, ds in anomalies.items() for d in ds if d.metric == "log_count" and not d.value
    }

    if failing:
        first_errors: dict[str, LogEvent] = {}
        for log in sorted(logs, key=lambda log: log.timestamp):
            if log.is_error and log.trace_id:
                first_errors.setdefault(log.trace_id, log)
        votes: Counter[tuple[str, str]] = Counter()
        for log in first_errors.values():
            named = next((s for s in silent if s in log.message), None)
            if named:
                votes[named, "went silent and its callers report it as failing"] += 1
            else:
                votes[log.service, "fails first in the affected traces"] += 1
        total = sum(votes.values())
        if total:
            return [Suspect(s, round(n / total, 2), why) for (s, why), n in votes.most_common()]

    if silent:
        return [Suspect(s, 1.0, "stopped logging") for s in sorted(silent)]

    if failing:
        # Nothing shows which service failed first, so the score stays low.
        rates = {
            s: max((d.value for d in ds if d.metric == "error_rate"), default=0)
            for s, ds in anomalies.items()
        }
        total = sum(rates.values()) or 1
        ranked = sorted(rates.items(), key=lambda item: -item[1])
        return [Suspect(s, round(r / total / 2, 2), "has the most errors") for s, r in ranked]

    worst = {s: max((abs(d.z_score) for d in ds), default=0) for s, ds in anomalies.items()}
    total = sum(worst.values()) or 1
    ranked = sorted(worst.items(), key=lambda item: -item[1])
    return [Suspect(s, round(z / total, 2), "deviates most from its baseline") for s, z in ranked]
