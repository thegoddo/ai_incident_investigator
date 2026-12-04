"""Kafka with at-least-once delivery, retries, dead-letter topics and trace propagation."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, ConsumerRecord
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from opentelemetry import propagate, trace
from pydantic import BaseModel, ValidationError

from incident_investigator.config import Settings

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)

LOGS = "logs"
ANOMALIES = "anomalies"
INCIDENTS = "incidents"


class Bus:
    def __init__(self, settings: Settings) -> None:
        self._bootstrap = settings.kafka_bootstrap
        self._prefix = settings.topic_prefix
        self._producer: AIOKafkaProducer | None = None

    async def __aenter__(self) -> "Bus":
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._bootstrap, enable_idempotence=True, linger_ms=5
        )
        await self._producer.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._producer.stop()

    async def create_topics(self) -> None:
        """One partition each: the detector relies on seeing logs in order."""
        admin = AIOKafkaAdminClient(bootstrap_servers=self._bootstrap)
        await admin.start()
        try:
            wanted = {self._prefix + name for name in (LOGS, ANOMALIES, INCIDENTS)}
            missing = wanted - set(await admin.list_topics())
            if missing:
                await admin.create_topics([NewTopic(name, 1, 1) for name in missing])
        finally:
            await admin.close()

    async def publish(self, topic: str, *messages: BaseModel) -> None:
        carrier: dict[str, str] = {}
        propagate.inject(carrier)
        headers = [(key, value.encode()) for key, value in carrier.items()]
        pending = [
            await self._producer.send(
                self._prefix + topic, message.model_dump_json().encode(), headers=headers
            )
            for message in messages
        ]
        await asyncio.gather(*pending)

    async def consume[T: BaseModel](
        self,
        topic: str,
        group: str,
        model: type[T],
        handler: Callable[[list[T]], Awaitable[None]],
        *,
        max_records: int = 500,
        backoff: Sequence[float] = (1, 2, 4, 8, 16, 30),
    ) -> None:
        """Run forever. Offsets are committed only after the handler succeeds."""
        consumer = AIOKafkaConsumer(
            self._prefix + topic,
            bootstrap_servers=self._bootstrap,
            group_id=self._prefix + group,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
            max_poll_interval_ms=15 * 60 * 1000,
        )
        await consumer.start()
        try:
            while True:
                batches = await consumer.getmany(timeout_ms=500, max_records=max_records)
                records = [record for batch in batches.values() for record in batch]
                if records:
                    await self._handle(topic, group, records, model, handler, backoff)
                    await consumer.commit()
        finally:
            await consumer.stop()

    async def _handle(
        self,
        topic: str,
        group: str,
        records: list[ConsumerRecord],
        model: type[BaseModel],
        handler: Callable,
        backoff: Sequence[float],
    ) -> None:
        messages, valid = [], []
        for record in records:
            try:
                messages.append(model.model_validate_json(record.value))
                valid.append(record)
            except ValidationError:
                logger.exception("Invalid message on %s at offset %s", topic, record.offset)
                await self._bury(topic, [record])
        if not messages:
            return

        # A batch can hold messages from many requests. Continue the newest trace, link the rest.
        contexts = {}
        for record in valid:
            context = propagate.extract({key: value.decode() for key, value in record.headers})
            span_context = trace.get_current_span(context).get_span_context()
            if span_context.is_valid:
                contexts[span_context.span_id] = (context, span_context)
        *others, newest = contexts.values() or [(None, None)]
        links = [trace.Link(span_context) for _, span_context in others]

        with tracer.start_as_current_span(
            f"{group} process", newest[0], trace.SpanKind.CONSUMER, links=links
        ) as span:
            span.set_attribute("messaging.destination.name", topic)
            span.set_attribute("messaging.batch.message_count", len(messages))
            for delay in (*backoff, None):
                try:
                    return await handler(messages)
                except Exception as error:
                    span.record_exception(error)
                    logger.exception("%s failed on %d messages", group, len(messages))
                    if delay is None:
                        await self._bury(topic, valid)
                    else:
                        await asyncio.sleep(delay)

    async def _bury(self, topic: str, records: list[ConsumerRecord]) -> None:
        for record in records:
            await self._producer.send_and_wait(
                f"{self._prefix}{topic}.dead", record.value, headers=list(record.headers)
            )
