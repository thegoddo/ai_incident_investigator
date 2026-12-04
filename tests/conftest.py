from uuid import uuid4

import asyncpg
import pytest
from redis.asyncio import Redis

from incident_investigator.bus import Bus
from incident_investigator.config import Settings
from incident_investigator.db import Base, connect


@pytest.fixture
def settings():
    """Real services, but never the development data: own database, Redis db and topics."""
    base = Settings(_env_file=None)
    return base.model_copy(
        update={
            "database_url": base.database_url.rsplit("/", 1)[0] + "/incidents_test",
            "redis_url": base.redis_url.rsplit("/", 1)[0] + "/15",
            "topic_prefix": f"test-{uuid4().hex[:8]}.",
            "otlp_endpoint": None,
            "anthropic_api_key": None,
            "gemini_api_key": None,
        }
    )


@pytest.fixture
async def sessions(settings):
    admin_url = settings.database_url.replace("+asyncpg", "").rsplit("/", 1)[0] + "/postgres"
    admin = await asyncpg.connect(admin_url)
    if not await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = 'incidents_test'"):
        await admin.execute("CREATE DATABASE incidents_test")
    await admin.close()

    engine, factory = connect(settings)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    yield factory
    await engine.dispose()


@pytest.fixture
async def redis(settings):
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


@pytest.fixture
async def bus(settings):
    async with Bus(settings) as running:
        yield running
