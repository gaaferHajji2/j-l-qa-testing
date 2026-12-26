"""Standalone Kafka -> Elasticsearch consumer for Locust error logs.

Run this in a separate process from Locust. It polls Kafka, buffers messages
until ``KAFKA_CONSUMER_BATCH_SIZE`` or ``KAFKA_CONSUMER_FLUSH_INTERVAL_SECONDS``
is reached, bulk-indexes them into Elasticsearch, and only then commits the
Kafka offsets. A batch that cannot be written is retained and retried.
"""
from __future__ import annotations

import json
import logging
import signal
import threading
import time
from typing import Any, Iterable

from confluent_kafka import Consumer, KafkaError, TopicPartition

from config import Settings, build_kafka_consumer_config, get_settings
from elasticsearch_client import ElasticsearchClient

logger = logging.getLogger(__name__)


class ErrorLogConsumer:
    """Persist error-only Locust events from Kafka into Elasticsearch."""

    def __init__(
        self,
        settings: Settings,
        *,
        consumer: Any | None = None,
        es_client: Any | None = None,
        clock=time.monotonic,
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._consumer = consumer if consumer is not None else Consumer(
            build_kafka_consumer_config(settings)
        )
        self._es = es_client if es_client is not None else ElasticsearchClient(settings)

        self._stop_event = threading.Event()
        self._pending_docs: list[dict[str, Any]] = []
        self._pending_offsets: dict[tuple[str, int], int] = {}
        self._pending_messages = 0
        self._batch_started_at: float | None = None

        self._stats: dict[str, int] = {
            "messages": 0,
            "indexed": 0,
            "invalid": 0,
            "committed": 0,
            "flushes": 0,
            "flush_failures": 0,
            "poll_errors": 0,
            "kafka_errors": 0,
        }

    def _install_signal_handlers(self) -> None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, self._handle_signal)
            except (ValueError, OSError):
                # Not running in the main thread (for example in a test).
                pass

    def _handle_signal(self, signum: int, _frame: Any) -> None:
        logger.info("Received signal %s; stopping consumer...", signum)
        self._stop_event.set()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        self._install_signal_handlers()
        try:
            self._es.ensure_ready()
            self._consumer.subscribe([self._settings.kafka_topic])
            logger.info(
                "Consuming %r from %r (group=%s, batch=%d, interval=%.1fs)",
                self._settings.kafka_topic,
                self._settings.kafka_bootstrap_servers,
                self._settings.kafka_consumer_group_id,
                self._settings.kafka_consumer_batch_size,
                self._settings.kafka_consumer_flush_interval_seconds,
            )

            while not self._stop_event.is_set():
                if self._pending_messages and self._flush_is_due():
                    if not self._flush_pending():
                        self._wait_before_retry()
                    continue

                capacity = self._settings.kafka_consumer_batch_size - self._pending_messages
                if capacity <= 0:
                    if not self._flush_pending():
                        self._wait_before_retry()
                    continue

                try:
                    messages = self._consumer.consume(
                        num_messages=capacity,
                        timeout=self._next_poll_timeout(),
                    )
                except Exception as exc:
                    self._stats["poll_errors"] += 1
                    logger.warning("Kafka consume failed; will retry: %s", exc)
                    self._wait_before_retry()
                    continue

                if messages:
                    self._handle_messages(messages)

                if self._pending_messages and (
                    self._pending_messages >= self._settings.kafka_consumer_batch_size
                    or self._flush_is_due()
                ):
                    if not self._flush_pending():
                        self._wait_before_retry()
        finally:
            self._shutdown()

    def _wait_before_retry(self) -> None:
        backoff = self._settings.kafka_consumer_retry_backoff_seconds
        if backoff > 0:
            self._stop_event.wait(backoff)

    def _flush_is_due(self) -> bool:
        if self._batch_started_at is None:
            return False
        age = self._clock() - self._batch_started_at
        return age >= self._settings.kafka_consumer_flush_interval_seconds

    def _next_poll_timeout(self) -> float:
        poll_timeout = self._settings.kafka_consumer_poll_timeout_seconds
        if self._batch_started_at is None:
            return poll_timeout
        remaining = (
            self._settings.kafka_consumer_flush_interval_seconds
            - (self._clock() - self._batch_started_at)
        )
        if remaining <= 0:
            return 0.0
        return max(0.01, min(poll_timeout, remaining))

    def _handle_messages(self, messages: Iterable[Any]) -> None:
        for msg in messages:
            error = msg.error()
            if error is not None:
                if error.code() == KafkaError._PARTITION_EOF:
                    continue
                self._stats["kafka_errors"] += 1
                logger.warning("Kafka consumer error: %s", error)
                continue

            if self._batch_started_at is None:
                self._batch_started_at = self._clock()
            self._pending_messages += 1
            self._stats["messages"] += 1

            partition = (msg.topic(), msg.partition())
            next_offset = int(msg.offset()) + 1
            current = self._pending_offsets.get(partition)
            if current is None or next_offset > current:
                self._pending_offsets[partition] = next_offset

            raw_value = msg.value()
            try:
                if raw_value is None:
                    raise ValueError("message value is empty")
                text = (
                    raw_value.decode("utf-8")
                    if isinstance(raw_value, (bytes, bytearray))
                    else str(raw_value)
                )
                document = json.loads(text)
                if not isinstance(document, dict):
                    raise ValueError("message value must be a JSON object")
            except Exception as exc:
                self._stats["invalid"] += 1
                logger.warning(
                    "Skipping malformed Kafka message at %s[%d]@%s: %s",
                    msg.topic(),
                    msg.partition(),
                    msg.offset(),
                    exc,
                )
                continue

            self._pending_docs.append(document)

    def _flush_pending(self) -> bool:
        if self._pending_messages == 0 and not self._pending_offsets:
            self._reset_batch()
            return True

        doc_count = len(self._pending_docs)
        message_count = self._pending_messages
        try:
            indexed = self._es.bulk_index(self._pending_docs) if self._pending_docs else 0

            offsets = [
                TopicPartition(topic, partition, next_offset)
                for (topic, partition), next_offset in self._pending_offsets.items()
            ]
            if offsets:
                self._consumer.commit(offsets=offsets, asynchronous=False)

            self._stats["indexed"] += int(indexed)
            self._stats["committed"] += message_count
            self._stats["flushes"] += 1
            logger.info(
                "Flushed %d document(s) from %d Kafka message(s) to Elasticsearch and committed offsets",
                indexed,
                message_count,
            )
            self._reset_batch()
            return True
        except Exception as exc:
            self._stats["flush_failures"] += 1
            logger.warning(
                "Flush failed for %d document(s) / %d message(s); batch retained for retry: %s",
                doc_count,
                message_count,
                exc,
            )
            return False

    def _reset_batch(self) -> None:
        self._pending_docs = []
        self._pending_offsets = {}
        self._pending_messages = 0
        self._batch_started_at = None

    def _shutdown(self) -> None:
        logger.info("Shutting down consumer...")
        if self._pending_messages:
            attempts = 3
            for attempt in range(attempts):
                if self._flush_pending():
                    break
                if attempt + 1 < attempts:
                    time.sleep(
                        min(
                            self._settings.kafka_consumer_retry_backoff_seconds * (2**attempt),
                            5.0,
                        )
                    )
            else:
                logger.warning(
                    "Could not flush %d pending message(s) during shutdown; "
                    "their offsets remain uncommitted and they will be redelivered",
                    self._pending_messages,
                )

        try:
            self._consumer.close()
        except Exception:
            logger.exception("Error while closing Kafka consumer")
        try:
            self._es.close()
        except Exception:
            logger.exception("Error while closing Elasticsearch client")
        logger.info("Consumer stopped. stats=%s", self._stats)


def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    ErrorLogConsumer(settings).run()


if __name__ == "__main__":
    main()
