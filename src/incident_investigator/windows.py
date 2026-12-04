"""Detector state in Redis, so the detector can restart without losing its baselines.

Time comes from the logs, not the clock: a window closes once logs `GRACE` seconds past
its end have arrived. Every step can safely run twice, because Kafka may redeliver.
"""

import json
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from redis.asyncio import Redis

from incident_investigator.detection import (
    Observation,
    WindowStats,
    detect,
    neighbours,
    window_start,
)
from incident_investigator.schemas import Anomaly, LogEvent

GRACE = 5
HISTORY = 120  # windows kept per service
NEW_NORMAL = 90  # after this many anomalous windows in a row, accept the change


class WindowStore:
    def __init__(self, redis: Redis, window_seconds: int) -> None:
        self._redis = redis
        self._seconds = window_seconds

    async def add(self, logs: list[LogEvent]) -> None:
        closed_until = float(await self._redis.get("detector:closed_until") or 0)
        async with self._redis.pipeline() as pipe:
            for log in logs:
                start = int(window_start(log.timestamp, self._seconds).timestamp())
                if start < closed_until:
                    continue
                # Keyed by log id, so a redelivered log overwrites itself.
                value = json.dumps([log.is_error, log.latency_ms, log.trace_id])
                pipe.hset(f"detector:window:{start}:{log.service}", str(log.id), value)
                pipe.sadd("detector:services", log.service)
                pipe.zadd("detector:open", {str(start): start})
            newest = max(log.timestamp.timestamp() for log in logs)
            pipe.zadd("detector:watermark", {"logs": newest}, gt=True)
            await pipe.execute()

    async def close_due(self, publish: Callable[[list[Anomaly]], Awaitable[None]]) -> None:
        """Close every finished window. It only counts as closed once its anomalies are out."""
        watermark = await self._redis.zscore("detector:watermark", "logs") or 0
        due = await self._redis.zrangebyscore(
            "detector:open", "-inf", watermark - self._seconds - GRACE
        )
        for start in map(int, due):
            if await self._is_complete(start):
                anomalies = await self._analyse(start)
                if anomalies:
                    await publish(anomalies)
            await self._forget(start)

    async def history(self, service: str) -> list[WindowStats]:
        rows = await self._redis.zrange(f"detector:history:{service}", 0, -1)
        return [WindowStats(**json.loads(row)["stats"]) for row in rows]

    async def _is_complete(self, start: int) -> bool:
        """False next to a gap in the stream: a half-filled window would look like an outage."""
        follows = float(await self._redis.get("detector:closed_until") or 0) == start
        continues = await self._redis.zscore("detector:open", str(start + self._seconds))
        return follows and continues is not None

    async def _analyse(self, start: int) -> list[Anomaly]:
        services = sorted(await self._redis.smembers("detector:services"))
        window: dict[str, list[Observation]] = defaultdict(list)
        for service in services:
            rows = await self._redis.hvals(f"detector:window:{start}:{service}")
            window[service] = [Observation(*json.loads(row)) for row in rows]

        for service, related in neighbours(window).items():
            if related:
                await self._redis.sadd(f"detector:neighbours:{service}", *related)

        anomalies = []
        for service in services:
            stats = WindowStats.from_observations(window[service])
            detection = detect(await self.history(service), stats)
            if detection:
                opened = datetime.fromtimestamp(start, UTC)
                related = await self._redis.smembers(f"detector:neighbours:{service}")
                anomalies.append(
                    Anomaly(
                        id=uuid5(NAMESPACE_URL, f"anomaly:{service}:{start}"),
                        service=service,
                        window_start=opened,
                        window_end=opened + timedelta(seconds=self._seconds),
                        score=detection.score,
                        deviations=detection.deviations,
                        related_services=sorted(related),
                    )
                )
                # Keep incidents out of the baseline, unless this is how things are now.
                if await self._redis.incr(f"detector:streak:{service}") < NEW_NORMAL:
                    continue
            else:
                await self._redis.delete(f"detector:streak:{service}")
            row = json.dumps({"start": start, "stats": asdict(stats)})
            await self._redis.zadd(f"detector:history:{service}", {row: start})
            await self._redis.zremrangebyrank(f"detector:history:{service}", 0, -HISTORY - 1)
        return anomalies

    async def _forget(self, start: int) -> None:
        services = await self._redis.smembers("detector:services")
        async with self._redis.pipeline() as pipe:
            pipe.set("detector:closed_until", start + self._seconds)
            pipe.zrem("detector:open", str(start))
            pipe.delete(*(f"detector:window:{start}:{service}" for service in services))
            await pipe.execute()
