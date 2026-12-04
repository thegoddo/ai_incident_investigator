"""Measures detection and root-cause accuracy on simulated faults.

    python -m incident_investigator.evaluate          # the results in the README
    python -m incident_investigator.evaluate --tune   # threshold sweep, on separate traffic

Every service gets every kind of fault at several severities, each with its own traffic.
Nothing here needs Kafka, Redis or PostgreSQL.
"""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import product

import numpy as np
from sklearn.ensemble import IsolationForest

from incident_investigator.detection import (
    THRESHOLD,
    Observation,
    WindowStats,
    anomaly_score,
    explain,
    harm,
    window_start,
    z_scores,
)
from incident_investigator.root_cause import rank_suspects
from incident_investigator.simulator import SERVICES, Fault, simulate

WINDOW = 10
LEARN, CLEAN, FAULTY = 60, 20, 6  # windows
START = datetime(2026, 1, 1, tzinfo=UTC)
SCENARIOS = [("errors", 0.1), ("errors", 0.2), ("errors", 1.0)]
SCENARIOS += [("latency", 0.1), ("latency", 0.2), ("latency", 1.0), ("crash", 1.0)]
METHODS = ("Isolation Forest", "Largest z-score", "Mahalanobis (used)")


def run(case: tuple[int, tuple[str, float], str]) -> dict:
    seed, (kind, severity), faulty_service = case
    fault_start = START + timedelta(seconds=(LEARN + CLEAN) * WINDOW)
    end = fault_start + timedelta(seconds=FAULTY * WINDOW)
    fault = Fault(kind, faulty_service, fault_start, end, severity)
    logs = simulate(START, (LEARN + CLEAN + FAULTY) * WINDOW, seed, fault=fault)

    observations = defaultdict(list)
    for log in logs:
        key = log.service, window_start(log.timestamp, WINDOW)
        observations[key].append(Observation(log.is_error, log.latency_ms, log.trace_id))

    clean, faulty, anomalies = [], [], {}
    for service in SERVICES:
        starts = [START + timedelta(seconds=i * WINDOW) for i in range(LEARN + CLEAN + FAULTY)]
        windows = [WindowStats.from_observations(observations[service, at]) for at in starts]
        history, tested = windows[:LEARN], windows[LEARN:]
        past, now = harm(z_scores(history, history)), harm(z_scores(history, tested))
        forest = IsolationForest(n_estimators=50, random_state=0).fit(past)
        mahalanobis = [anomaly_score(history, w) for w in tested]
        scores = np.column_stack([-forest.score_samples(now), now.max(axis=1), mahalanobis])

        clean.append(scores[:CLEAN])
        if service == faulty_service:
            faulty = scores[CLEAN:]
        found = [
            deviation
            for window, score in zip(tested[CLEAN:], mahalanobis[CLEAN:], strict=True)
            if score >= THRESHOLD
            for deviation in explain(history, window)
        ]
        if found:
            anomalies[service] = found

    during = [log for log in logs if fault_start <= log.timestamp < end]
    suspects = rank_suspects(during, anomalies) if anomalies else []
    return {
        "scenario": (kind, severity),
        "clean": np.vstack(clean),
        "faulty": faulty,
        "correct": bool(suspects) and suspects[0].service == faulty_service,
    }


def report(results: list[dict]) -> None:
    clean = np.vstack([r["clean"] for r in results])
    subtle = np.vstack([r["faulty"] for r in results if r["scenario"][1] < 1])
    print(f"{len(results)} faults, {len(clean)} fault-free service-windows of {WINDOW} s\n")

    print("| Detector | Subtle fault windows caught at a 0.1% false-alarm rate |\n|---|---|")
    for i, method in enumerate(METHODS):
        caught = subtle[:, i] > np.quantile(clean[:, i], 0.999)
        print(f"| {method} | {caught.mean():.0%} |")

    alarms = (clean[:, 2] >= THRESHOLD).mean()
    print(f"\nAt the shipped threshold ({THRESHOLD:g}) the false-alarm rate is {alarms:.3%}.\n")
    print("| Fault | Severity | Detected within 60 s | Median delay | Root cause ranked first |")
    print("|---|---|---|---|---|")
    for kind, severity in SCENARIOS:
        group = [r for r in results if r["scenario"] == (kind, severity)]
        hits = [np.flatnonzero(r["faulty"][:, 2] >= THRESHOLD) for r in group]
        delays = [(h[0] + 1) * WINDOW for h in hits if len(h)]
        delay = f"{np.median(delays):.0f} s" if delays else "-"
        correct = sum(r["correct"] for r in group)
        print(
            f"| {kind} | {severity:.0%} | {len(delays)}/{len(group)} | {delay} "
            f"| {correct}/{len(group)} |"
        )


def tune(results: list[dict]) -> None:
    clean = np.vstack([r["clean"] for r in results])[:, 2]
    subtle = np.vstack([r["faulty"] for r in results if r["scenario"][1] < 1])[:, 2]
    print("| Threshold | False-alarm rate | Subtle fault windows caught |\n|---|---|---|")
    for threshold in (25, 50, 75, 100, 150, 200, 300):
        print(
            f"| {threshold} | {(clean >= threshold).mean():.3%} "
            f"| {(subtle >= threshold).mean():.0%} |"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--tune", action="store_true")
    args = parser.parse_args()

    first_seed = 1_000_000 if args.tune else 0
    combinations = product(SCENARIOS, SERVICES, range(args.repeats))
    cases = [(first_seed + i, s, service) for i, (s, service, _) in enumerate(combinations)]
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(run, cases))
    tune(results) if args.tune else report(results)


if __name__ == "__main__":
    main()
