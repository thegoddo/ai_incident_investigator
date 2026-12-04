import asyncio
from uuid import uuid4

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel

from incident_investigator.schemas import IncidentChanged

pytestmark = pytest.mark.integration


class Garbage(BaseModel):
    nonsense: int = 1


async def run_until(done: asyncio.Event, *consumers):
    tasks = [asyncio.create_task(c) for c in consumers]
    try:
        await asyncio.wait_for(done.wait(), 30)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def test_published_messages_reach_the_consumer(bus):
    sent = IncidentChanged(incident_id=uuid4())
    received, done = [], asyncio.Event()

    async def handler(messages):
        received.extend(messages)
        done.set()

    await bus.publish("jobs", sent)
    await run_until(done, bus.consume("jobs", "group", IncidentChanged, handler))
    assert received == [sent]


async def test_a_failing_batch_is_retried(bus):
    attempts, done = [], asyncio.Event()

    async def handler(messages):
        attempts.append(messages)
        if len(attempts) < 3:
            raise RuntimeError("database is down")
        done.set()

    await bus.publish("jobs", IncidentChanged(incident_id=uuid4()))
    await run_until(done, bus.consume("jobs", "group", IncidentChanged, handler, backoff=(0, 0, 0)))
    assert len(attempts) == 3


async def test_a_batch_that_never_succeeds_goes_to_the_dead_letter_topic(bus):
    sent = IncidentChanged(incident_id=uuid4())
    dead, done = [], asyncio.Event()

    async def broken(messages):
        raise RuntimeError("bug")

    async def collect(messages):
        dead.extend(messages)
        done.set()

    await bus.publish("jobs", sent)
    await run_until(
        done,
        bus.consume("jobs", "group", IncidentChanged, broken, backoff=(0,)),
        bus.consume("jobs.dead", "dead", IncidentChanged, collect),
    )
    assert dead == [sent]


async def test_an_invalid_message_is_set_aside_without_blocking_valid_ones(bus):
    good = IncidentChanged(incident_id=uuid4())
    received, done = [], asyncio.Event()

    async def handler(messages):
        received.extend(messages)
        done.set()

    await bus.publish("jobs", Garbage(), good)
    await run_until(done, bus.consume("jobs", "group", IncidentChanged, handler))
    assert received == [good]


async def test_the_consumer_continues_the_producers_trace(bus):
    trace.set_tracer_provider(TracerProvider())
    seen, done = [], asyncio.Event()

    async def handler(messages):
        seen.append(trace.get_current_span().get_span_context().trace_id)
        done.set()

    with trace.get_tracer("test").start_as_current_span("request") as span:
        await bus.publish("jobs", IncidentChanged(incident_id=uuid4()))
    await run_until(done, bus.consume("jobs", "group", IncidentChanged, handler))
    assert seen == [span.get_span_context().trace_id]
