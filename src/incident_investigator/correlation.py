"""Decides whether an anomaly is part of an incident that is already open."""

from datetime import datetime, timedelta

from incident_investigator.schemas import Anomaly

MAX_GAP = timedelta(minutes=2)


def belongs_to(anomaly: Anomaly, services: set[str], last_seen: datetime) -> bool:
    """Close in time, and in the same service or one that shares traces with it."""
    close_in_time = abs(anomaly.window_start - last_seen) <= MAX_GAP
    connected = anomaly.service in services or not services.isdisjoint(anomaly.related_services)
    return close_in_time and connected
