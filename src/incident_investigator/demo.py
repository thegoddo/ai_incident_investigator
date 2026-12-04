"""Replays up to eight minutes of simulated traffic that ends in a fault, then shows the report."""

import time
from datetime import UTC, datetime, timedelta

import httpx

from incident_investigator.correlation import MAX_GAP
from incident_investigator.simulator import Fault, simulate

SECONDS = 480
FAULT_SECONDS = 60
TIMEOUT = 600


def live_incidents(client: httpx.Client) -> list[dict]:
    incidents = client.get("/v1/incidents").raise_for_status().json()
    return [incident for incident in incidents if not incident["upload_name"]]


def play(url: str, service: str, kind: str) -> None:
    now = datetime.now(UTC)
    start = now - timedelta(seconds=SECONDS)
    fault = Fault(kind, service, now - timedelta(seconds=FAULT_SECONDS), now)

    with httpx.Client(base_url=url, timeout=30) as client:
        for incident in live_incidents(client):
            last_seen = datetime.fromisoformat(incident["last_seen_at"])
            free_at = last_seen + MAX_GAP
            wait = (free_at - fault.start).total_seconds() + 10
            if wait > 0:
                raise SystemExit(
                    f"The last incident is too recent, so this fault would be added to it. "
                    f"Try again in {wait:.0f} seconds."
                )
            # Continue after the previous demo instead of writing over its traffic.
            start = max(start, last_seen + timedelta(seconds=15))

        seconds = int((now - start).total_seconds())
        logs = simulate(start, seconds, seed=int(now.timestamp()), fault=fault)
        print(f"Sending {len(logs)} logs. Injected fault: {kind} in {service}")
        for i in range(0, len(logs), 1000):
            batch = [log.model_dump(mode="json") for log in logs[i : i + 1000]]
            client.post("/v1/logs", json={"logs": batch}).raise_for_status()

        print("Waiting for the investigation...")
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            for incident in live_incidents(client):
                seen = datetime.fromisoformat(incident["last_seen_at"])
                if seen > fault.start and incident["status"] == "investigated":
                    return show(incident, url)
            time.sleep(2)
    raise SystemExit("No incident was reported. Are the workers running?")


def show(incident: dict, url: str) -> None:
    report = incident["report"]
    print(f"\nAffected services: {', '.join(incident['services'])}")
    print(f"Root cause: {report['root_cause_service']} ({report['confidence']} confidence)")
    print(f"\n{report['summary']}\n{report['root_cause']}\n\nEvidence:")
    for item in report["evidence"]:
        print(f"  - {item['shows']}  [log {item['log_id']}]")
    print("\nNext steps:")
    for step in report["next_steps"]:
        print(f"  - {step}")
    print(f"\nMethod: {report['method']}. Details: {url}/v1/incidents/{incident['id']}")
