"""Turns an uploaded log file into an incident, using the same detector as live traffic."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from incident_investigator.db import AnomalyRow, Incident, Sessions
from incident_investigator.detection import (
    MIN_HISTORY,
    MIN_SPREAD,
    Observation,
    WindowStats,
    detect,
)
from incident_investigator.schemas import Anomaly, Deviation, LogEvent
from incident_investigator.store import save_logs

MIN_WINDOW = 10  # seconds
MAX_WINDOWS = 200


def unusual_windows(logs: list[LogEvent]) -> list[Anomaly]:
    """Windows end at the last line, because that is where a crashing program leaves its error."""
    end = logs[-1].timestamp
    length = (end - logs[0].timestamp).total_seconds()
    seconds = max(MIN_WINDOW, length / MAX_WINDOWS)
    count = int(length // seconds)

    windows: dict[str, list[list[Observation]]] = defaultdict(lambda: [[] for _ in range(count)])
    for log in logs:
        age = int((end - log.timestamp).total_seconds() // seconds)
        if age < count:
            observation = Observation(log.is_error, log.latency_ms, log.trace_id)
            windows[log.service][count - 1 - age].append(observation)

    anomalies = []
    for service, observed in windows.items():
        if sum(map(bool, observed)) < MIN_HISTORY:
            continue  # It logs too rarely to know what is normal.
        history: list[WindowStats] = []
        for i, window in enumerate(observed):
            stats = WindowStats.from_observations(window)
            detection = detect(history, stats)
            if detection is None:
                history.append(stats)
                continue
            opened = end - timedelta(seconds=(count - i) * seconds)
            anomalies.append(
                Anomaly(
                    id=uuid4(),
                    service=service,
                    window_start=opened,
                    window_end=opened + timedelta(seconds=seconds),
                    score=detection.score,
                    deviations=detection.deviations,
                )
            )
    return anomalies


def failing_services(logs: list[LogEvent]) -> list[Anomaly]:
    """For files too short to show what is normal: every service that logged errors."""
    by_service: dict[str, list[LogEvent]] = defaultdict(list)
    for log in logs:
        by_service[log.service].append(log)

    anomalies = []
    for service, own in by_service.items():
        errors = [log for log in own if log.is_error]
        if errors:
            rate = len(errors) / len(own)
            z_score = round(rate / MIN_SPREAD[1], 1)
            anomalies.append(
                Anomaly(
                    id=uuid4(),
                    service=service,
                    window_start=errors[0].timestamp,
                    window_end=errors[-1].timestamp,
                    score=round(z_score**2, 1),
                    deviations=[
                        Deviation(metric="error_rate", value=rate, baseline=0, z_score=z_score)
                    ],
                )
            )
    return anomalies


def find_anomalies(logs: list[LogEvent]) -> list[Anomaly]:
    return unusual_windows(logs) or failing_services(logs)


async def create_incident(
    sessions: Sessions, name: str, logs: list[LogEvent], anomalies: list[Anomaly] | None = None
) -> Incident:
    """Every file is kept as an investigation. One where nothing looks wrong has no affected
    services, covers the whole file, and counts as already investigated: there is nothing to ask."""
    anomalies = find_anomalies(logs) if anomalies is None else anomalies
    if anomalies:
        start = min(a.window_start for a in anomalies)
        end = max(a.window_end for a in anomalies)
    else:
        start = min(log.timestamp for log in logs)
        end = max(log.timestamp for log in logs)
    incident = Incident(
        id=uuid4(),
        upload_name=name,
        started_at=start,
        last_seen_at=end,
        services=sorted({a.service for a in anomalies}),
        revision=1,
        revised_at=datetime.now(UTC),
        investigated_revision=0 if anomalies else 1,
    )
    await save_logs(sessions, logs, upload_id=incident.id)
    async with sessions.begin() as session:
        session.add(incident)
        await session.flush()
        session.add_all(AnomalyRow.of(anomaly, incident.id) for anomaly in anomalies)
    return incident
