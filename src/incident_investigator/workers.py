"""The event-driven pipeline. Each worker is its own Kafka consumer group.

logs -> storage  -> PostgreSQL
     -> detector -> anomalies -> correlator -> incidents -> investigator
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from redis.asyncio import Redis

from incident_investigator.bus import ANOMALIES, INCIDENTS, LOGS, Bus
from incident_investigator.config import Settings
from incident_investigator.db import Sessions, connect
from incident_investigator.investigator import build_model, run_investigation
from incident_investigator.keys import saved_key
from incident_investigator.schemas import Anomaly, IncidentChanged, LogEvent
from incident_investigator.store import record_anomaly, save_logs
from incident_investigator.windows import WindowStore


@dataclass(frozen=True)
class Resources:
    settings: Settings
    bus: Bus
    sessions: Sessions
    redis: Redis


async def storage(r: Resources) -> None:
    async def handle(logs: list[LogEvent]) -> None:
        await save_logs(r.sessions, logs)

    await r.bus.consume(LOGS, "storage", LogEvent, handle)


async def detector(r: Resources) -> None:
    """Run a single instance: closing windows relies on seeing all logs in order."""
    windows = WindowStore(r.redis, r.settings.window_seconds)

    async def publish(anomalies: list[Anomaly]) -> None:
        await r.bus.publish(ANOMALIES, *anomalies)

    async def handle(logs: list[LogEvent]) -> None:
        await windows.add(logs)
        await windows.close_due(publish)

    await r.bus.consume(LOGS, "detector", LogEvent, handle)


async def correlator(r: Resources) -> None:
    async def handle(anomalies: list[Anomaly]) -> None:
        for anomaly in anomalies:
            incident = await record_anomaly(r.sessions, anomaly)
            if incident.investigated_revision < incident.revision:
                await r.bus.publish(INCIDENTS, IncidentChanged(incident_id=incident.id))

    await r.bus.consume(ANOMALIES, "correlator", Anomaly, handle)


async def investigator(r: Resources) -> None:
    async def handle(changes: list[IncidentChanged]) -> None:
        for change in changes:
            # Read the key each time, so one added in the web app is used straight away.
            model = build_model(r.settings, await saved_key(r.sessions))
            await run_investigation(r.sessions, r.settings, change.incident_id, model)

    await r.bus.consume(INCIDENTS, "investigator", IncidentChanged, handle, max_records=1)


WORKERS: dict[str, Callable[[Resources], Awaitable[None]]] = {
    "storage": storage,
    "detector": detector,
    "correlator": correlator,
    "investigator": investigator,
}


async def run_workers(settings: Settings, names: list[str]) -> None:
    engine, sessions = connect(settings)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        async with Bus(settings) as bus, asyncio.TaskGroup() as group:
            resources = Resources(settings, bus, sessions, redis)
            for name in names:
                group.create_task(WORKERS[name](resources), name=name)
    finally:
        await redis.aclose()
        await engine.dispose()
