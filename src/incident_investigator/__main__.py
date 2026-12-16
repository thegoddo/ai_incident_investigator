import argparse
import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from sqlalchemy import select, text

from incident_investigator import demo
from incident_investigator.api import create_app
from incident_investigator.bus import Bus
from incident_investigator.config import Settings
from incident_investigator.db import Base, Incident, Sessions, connect
from incident_investigator.investigator import build_model, run_investigation
from incident_investigator.keys import saved_key
from incident_investigator.simulator import SERVICES
from incident_investigator.telemetry import setup_tracing
from incident_investigator.uploads import delete_uploads, save_upload
from incident_investigator.workers import WORKERS, run_workers

logger = logging.getLogger(__name__)

SAMPLE = Path("web/public/sample.log")  # From the repository root, or /app in the image.


async def load_sample(settings: Settings, sessions: Sessions) -> None:
    """Give a demo without uploads one finished investigation to show."""
    async with sessions() as session:
        uploads = select(Incident.id).where(Incident.upload_name.is_not(None)).limit(1)
        if await session.scalar(uploads):
            return
    try:
        body = await asyncio.to_thread(SAMPLE.read_bytes)
    except FileNotFoundError:
        logger.warning("No sample was loaded: %s is not in this folder", SAMPLE)
        return
    incident, _, _ = await save_upload(sessions, SAMPLE.name, body)
    model = build_model(settings, await saved_key(sessions))
    await run_investigation(sessions, settings, incident.id, model)
    logger.info("Loaded %s as incident %s", SAMPLE, incident.id)


async def initialise(settings: Settings) -> None:
    engine, sessions = connect(settings)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        # For databases created before files could be uploaded.
        for change in (
            "ALTER TABLE logs ADD COLUMN IF NOT EXISTS upload_id uuid",
            "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS upload_name text",
            "CREATE INDEX IF NOT EXISTS ix_logs_upload_id ON logs (upload_id)",
        ):
            await connection.execute(text(change))
    if not settings.live:
        await load_sample(settings, sessions)
    await engine.dispose()
    if settings.live:
        async with Bus(settings) as bus:
            await bus.create_topics()


async def cleanup(settings: Settings, days: int) -> None:
    engine, sessions = connect(settings)
    deleted = await delete_uploads(sessions, datetime.now(UTC) - timedelta(days=days))
    logger.info("Deleted %d uploads older than %d days", deleted, days)
    if not settings.live:
        await load_sample(settings, sessions)
    await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="incident-investigator")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "init", help="create the database tables and, for live logs, the Kafka topics"
    )
    api = commands.add_parser("api", help="serve the HTTP API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    worker = commands.add_parser("worker", help="run pipeline workers (default: all)")
    worker.add_argument("names", nargs="*", metavar="name", help=", ".join(WORKERS))
    play = commands.add_parser("demo", help="send simulated logs with a fault in them")
    play.add_argument("--service", choices=SERVICES, default="payments")
    play.add_argument("--fault", choices=["errors", "latency", "crash"], default="errors")
    play.add_argument("--url", default="http://127.0.0.1:8000")
    clean = commands.add_parser("cleanup", help="delete old uploaded files and their incidents")
    clean.add_argument("--days", type=int, required=True, help="keep uploads newer than this")
    args = parser.parse_args()

    settings = Settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "init":
        asyncio.run(initialise(settings))
    elif args.command == "cleanup":
        if args.days < 1:
            parser.error("--days must be at least 1")
        asyncio.run(cleanup(settings, args.days))
    elif args.command == "api":
        setup_tracing(settings, "incident-investigator-api")
        uvicorn.run(create_app(settings), host=args.host, port=args.port)
    elif args.command == "worker":
        unknown = set(args.names) - set(WORKERS)
        if unknown:
            parser.error(f"unknown worker: {', '.join(unknown)}")
        setup_tracing(settings, "incident-investigator-worker")
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(run_workers(settings, args.names or list(WORKERS)))
    else:
        demo.play(args.url, args.service, args.fault)


if __name__ == "__main__":
    main()
