from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from incident_investigator.config import Settings
from incident_investigator.schemas import Anomaly

Sessions = async_sessionmaker[AsyncSession]


class Base(DeclarativeBase):
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        str: Text,
        list[str]: ARRAY(Text),
        dict[str, Any]: JSONB,
        list[dict[str, Any]]: JSONB,
    }


class Log(Base):
    __tablename__ = "logs"
    __table_args__ = (Index("ix_logs_service_timestamp", "service", "timestamp"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(index=True)
    service: Mapped[str]
    level: Mapped[str]
    message: Mapped[str]
    template: Mapped[str]  # The message with its variable parts removed.
    trace_id: Mapped[str | None] = mapped_column(index=True)
    latency_ms: Mapped[float | None]
    # The incident an uploaded log belongs to. Live logs have none.
    upload_id: Mapped[UUID | None] = mapped_column(index=True)


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    upload_name: Mapped[str | None]  # Set if the logs came from a file.
    started_at: Mapped[datetime]
    last_seen_at: Mapped[datetime]
    services: Mapped[list[str]]
    # The revision grows when the incident spreads, which makes the last report outdated.
    revision: Mapped[int] = mapped_column(default=1)
    revised_at: Mapped[datetime]
    investigated_revision: Mapped[int] = mapped_column(default=0)
    report: Mapped[dict[str, Any] | None]
    anomalies: Mapped[list["AnomalyRow"]] = relationship(order_by="AnomalyRow.window_start")


class AnomalyRow(Base):
    __tablename__ = "anomalies"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"), index=True)
    service: Mapped[str]
    window_start: Mapped[datetime]
    window_end: Mapped[datetime]
    score: Mapped[float]
    deviations: Mapped[list[dict[str, Any]]]

    @classmethod
    def of(cls, anomaly: Anomaly, incident_id: UUID) -> "AnomalyRow":
        return cls(
            incident_id=incident_id,
            **anomaly.model_dump(mode="json", include={"deviations"}),
            **anomaly.model_dump(exclude={"deviations", "related_services"}),
        )


def connect(settings: Settings) -> tuple[AsyncEngine, Sessions]:
    # A hosted database such as Neon drops idle connections when it goes to sleep.
    engine = create_async_engine(settings.database_url, pool_pre_ping=not settings.live)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


class Setting(Base):
    """A value changed from the web app, such as the API key added there."""

    __tablename__ = "settings"

    name: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict[str, Any]]
