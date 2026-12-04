import argparse
import asyncio
import contextlib
import logging

import uvicorn
from sqlalchemy import text

from incident_investigator import demo
from incident_investigator.api import create_app
from incident_investigator.bus import Bus
from incident_investigator.config import Settings
from incident_investigator.db import Base, connect
from incident_investigator.simulator import SERVICES
from incident_investigator.telemetry import setup_tracing
from incident_investigator.workers import WORKERS, run_workers


async def initialise(settings: Settings) -> None:
    engine, _ = connect(settings)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        # For databases created before files could be uploaded.
        for change in (
            "ALTER TABLE logs ADD COLUMN IF NOT EXISTS upload_id uuid",
            "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS upload_name text",
            "CREATE INDEX IF NOT EXISTS ix_logs_upload_id ON logs (upload_id)",
        ):
            await connection.execute(text(change))
    await engine.dispose()
    async with Bus(settings) as bus:
        await bus.create_topics()


def main() -> None:
    parser = argparse.ArgumentParser(prog="incident-investigator")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the database tables and Kafka topics")
    api = commands.add_parser("api", help="serve the HTTP API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    worker = commands.add_parser("worker", help="run pipeline workers (default: all)")
    worker.add_argument("names", nargs="*", metavar="name", help=", ".join(WORKERS))
    play = commands.add_parser("demo", help="send simulated logs with a fault in them")
    play.add_argument("--service", choices=SERVICES, default="payments")
    play.add_argument("--fault", choices=["errors", "latency", "crash"], default="errors")
    play.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    settings = Settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "init":
        asyncio.run(initialise(settings))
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
