"""Investigates uploads inside the API process, for a demo that runs without Kafka and workers."""

import asyncio
import logging
from uuid import UUID
from weakref import WeakValueDictionary

from sqlalchemy import select

from incident_investigator.config import Settings
from incident_investigator.db import Incident, Sessions
from incident_investigator.investigator import build_model, run_investigation
from incident_investigator.keys import SavedKey, saved_key

logger = logging.getLogger(__name__)

AT_ONCE = 3  # A slow model must not hold up every other visitor.


class LocalInvestigator:
    def __init__(self, sessions: Sessions, settings: Settings) -> None:
        self._sessions = sessions
        self._settings = settings
        self._tasks: set[asyncio.Task[None]] = set()  # asyncio itself keeps only weak references.
        self._slots = asyncio.Semaphore(AT_ONCE)
        # One at a time per incident, so asking twice does not pay for two investigations.
        self._turns: WeakValueDictionary[UUID, asyncio.Lock] = WeakValueDictionary()

    async def __aenter__(self) -> "LocalInvestigator":
        # No queue remembers what a restart interrupted, but the database does.
        async with self._sessions() as session:
            unfinished = await session.scalars(
                select(Incident.id)
                .where(
                    Incident.upload_name.is_not(None),
                    Incident.investigated_revision < Incident.revision,
                )
                .order_by(Incident.revised_at)
            )
            for incident_id in unfinished:
                self.start(incident_id)
        return self

    async def __aexit__(self, *_: object) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def start(self, incident_id: UUID, own_key: SavedKey | None = None) -> None:
        """A visitor's own key is kept in memory until their investigation ends, never saved."""
        task = asyncio.create_task(self._investigate(incident_id, own_key))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _investigate(self, incident_id: UUID, own_key: SavedKey | None) -> None:
        turn = self._turns.setdefault(incident_id, asyncio.Lock())
        try:
            async with turn, self._slots:
                key = own_key or await saved_key(self._sessions)
                model = build_model(self._settings, key)
                await run_investigation(self._sessions, self._settings, incident_id, model)
        except Exception:
            logger.exception("Investigating incident %s failed", incident_id)
