"""Generates realistic logs for a small shop, with optional injected faults.

Every request walks the call graph and each service logs when it finishes, so a
callee always logs before its caller, as it would in production.
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from incident_investigator.schemas import Level, LogEvent

# Each request follows one of these paths. A service calls everything nested below it.
PATHS: list[tuple[str, dict]] = [
    ("gateway", {"checkout": {"inventory": {"orders-db": {}}, "payments": {}}}),
    ("gateway", {"catalog": {"cache": {}}}),
    ("email-worker", {}),
]
PATH_WEIGHTS = [5, 4, 3]
SERVICES = [
    "gateway", "checkout", "inventory", "orders-db", "payments", "catalog", "cache", "email-worker",
]  # fmt: skip

FAULT_MESSAGES = {
    "gateway": "TLS handshake failed: certificate expired",
    "checkout": "NullPointerException in CartValidator.applyDiscount",
    "inventory": "stock reservation deadlock detected, transaction {n} rolled back",
    "orders-db": "too many connections: pool exhausted ({n} waiting)",
    "payments": "card provider returned HTTP 503 for charge {n}",
    "catalog": "KeyError: 'price_v2' while rendering product {n}",
    "cache": "OOM command not allowed when used memory > 'maxmemory'",
    "email-worker": "SMTP authentication failed for message {n}",
}


@dataclass(frozen=True)
class Fault:
    kind: Literal["errors", "latency", "crash"]
    service: str
    start: datetime
    end: datetime
    severity: float = 1.0  # 1.0 is an outage, 0.1 is barely noticeable

    def hits(self, service: str, at: datetime) -> bool:
        return service == self.service and self.start <= at < self.end


def simulate(
    start: datetime,
    seconds: int,
    seed: int,
    requests_per_second: int = 12,
    fault: Fault | None = None,
) -> list[LogEvent]:
    rng = random.Random(seed)
    logs: list[LogEvent] = []

    def call(service: str, children: dict, at: datetime, trace_id: str) -> tuple[datetime, bool]:
        """Run one service and everything below it. Returns when it finished and if it worked."""
        faulty = fault is not None and fault.hits(service, at)
        if faulty and fault.kind == "crash":
            return at + timedelta(milliseconds=1), False

        own_ms = rng.lognormvariate(2.7, 0.35)
        if faulty and fault.kind == "latency":
            own_ms *= 1 + 24 * fault.severity
        # Most of the work comes before calling other services, the rest after they answer.
        now = at + timedelta(milliseconds=own_ms * 0.7)

        problem = None
        for child, grandchildren in children.items():
            now, ok = call(child, grandchildren, now, trace_id)
            if not ok:
                problem = f"call to {child} failed"
                break
        now += timedelta(milliseconds=own_ms * 0.3)
        if (
            problem is None
            and faulty
            and fault.kind == "errors"
            and rng.random() < 0.6 * fault.severity
        ):
            problem = FAULT_MESSAGES[service].format(n=rng.randint(1000, 9999))
        if problem is None and rng.random() < 0.004:
            problem = f"request {rng.randint(1000, 9999)} rejected: invalid payload"

        logs.append(
            LogEvent(
                id=UUID(int=rng.getrandbits(128)),
                timestamp=now,
                service=service,
                level=Level.ERROR if problem else Level.INFO,
                message=problem or "request completed",
                trace_id=trace_id,
                latency_ms=round((now - at).total_seconds() * 1000, 2),
            )
        )
        return now, problem is None

    for second in range(seconds):
        for _ in range(requests_per_second):
            service, children = rng.choices(PATHS, PATH_WEIGHTS)[0]
            at = start + timedelta(seconds=second + rng.random())
            call(service, children, at, f"{rng.getrandbits(128):032x}")

    return sorted(logs, key=lambda log: log.timestamp)
