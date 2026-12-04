from datetime import UTC, datetime, timedelta
from uuid import uuid4

from incident_investigator.correlation import belongs_to
from incident_investigator.schemas import Anomaly

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def anomaly(service, after=0, related=()):
    start = T0 + timedelta(seconds=after)
    return Anomaly(
        id=uuid4(),
        service=service,
        window_start=start,
        window_end=start + timedelta(seconds=10),
        score=0.1,
        deviations=[],
        related_services=list(related),
    )


def test_same_service_soon_after_joins():
    assert belongs_to(anomaly("payments", 60), {"payments"}, T0)


def test_dependency_soon_after_joins():
    assert belongs_to(anomaly("checkout", 60, ["payments"]), {"payments"}, T0)


def test_unrelated_service_does_not_join():
    assert not belongs_to(anomaly("email", 60, ["smtp"]), {"payments"}, T0)


def test_same_service_much_later_is_a_new_incident():
    assert not belongs_to(anomaly("payments", 3600), {"payments"}, T0)


def test_an_anomaly_long_before_the_incident_does_not_join():
    assert not belongs_to(anomaly("payments", -3600), {"payments"}, T0)
