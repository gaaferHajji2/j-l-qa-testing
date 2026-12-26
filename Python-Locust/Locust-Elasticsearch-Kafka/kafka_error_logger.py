"""Buffered, non-blocking Kafka producer for error-only Locust events.

The logger buffers serialized error documents in memory and sends them to Kafka
when either threshold is reached first:

* ``ERROR_LOG_BATCH_SIZE`` documents are buffered, or
* ``ERROR_LOG_FLUSH_INTERVAL_SECONDS`` has elapsed since the first buffered event.

A bounded buffer protects the Locust process from memory growth and from
blocking load generation if Kafka is slow or unavailable.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from typing import Any, Callable, Mapping

from confluent_kafka import Producer

from config import Settings, build_kafka_producer_config

logger = logging.getLogger(__name__)


class KafkaErrorLogger:
    """Buffer error documents and asynchronously produce them to Kafka."""

    def __init__(
        self,
        settings: Settings,
        *,
        producer: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._topic = settings.kafka_topic
        self._batch_size = settings.error_log_batch_size
        self._flush_interval = settings.error_log_flush_interval_seconds
        self._max_buffered = settings.error_log_max_buffered_messages
        self._flush_timeout = settings.kafka_flush_timeout_seconds
        self._clock = clock

        self._producer = producer if producer is not None else Producer(
            build_kafka_producer_config(settings)
        )
        self._buffer: deque[bytes] = deque()
        self._batch_started_at: float | None = None
        self._lock = threading.Lock()
        self._closed = False

        self._enqueued = 0
        self._dropped = 0
        self._produce_failures = 0
        self._delivered = 0
        self._delivery_failures = 0

        self._stop_event = threading.Event()
        self._flusher_thread: threading.Thread | None = None
        self._start_background_flusher()

    def _start_background_flusher(self) -> None:
        # The timer guarantees that a partially filled batch is still sent when
        # no new errors arrive and no count threshold is reached.
        self._flusher_thread = threading.Thread(
            target=self._flusher_loop,
            name="kafka-error-log-flusher",
            daemon=True,
        )
        self._flusher_thread.start()

    def _flusher_loop(self) -> None:
        while not self._stop_event.wait(self._flush_interval):
            try:
                self._flush_if_due()
            except Exception:  # pragma: no cover - defensive, logging must never break the test
                logger.exception("Periodic Kafka error-log flush failed")

    def _flush_if_due(self) -> int:
        now = self._clock()
        with self._lock:
            if (
                self._closed
                or not self._buffer
                or self._batch_started_at is None
                or now - self._batch_started_at < self._flush_interval
            ):
                return 0
            return self._flush_locked()

    def log_error(self, error: Mapping[str, Any]) -> bool:
        """Queue one error document.

        Returns ``True`` when the document was buffered and ``False`` when it was
        dropped because the buffer is full or the logger is already closed.
        This method never raises for a full Kafka queue; it preserves the caller's
        request latency and reports overload through stats/logs instead.
        """
        payload = json.dumps(
            error,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        ).encode("utf-8")

        with self._lock:
            if self._closed:
                return False

            if len(self._buffer) >= self._max_buffered:
                self._dropped += 1
                if self._dropped == 1 or self._dropped % 1000 == 0:
                    logger.warning(
                        "Kafka error buffer full (%d messages); dropping errors (dropped=%d)",
                        self._max_buffered,
                        self._dropped,
                    )
                return False

            now = self._clock()
            if not self._buffer:
                self._batch_started_at = now
            self._buffer.append(payload)
            self._enqueued += 1

            if len(self._buffer) >= self._batch_size:
                self._flush_locked()
            return True

    def _flush_locked(self) -> int:
        """Enqueue buffered messages with the non-blocking librdkafka producer.

        The caller must hold ``self._lock``.
        """
        if not self._buffer:
            self._batch_started_at = None
            return 0

        batch = list(self._buffer)
        self._buffer.clear()
        self._batch_started_at = None
        sent = 0

        for index, payload in enumerate(batch):
            try:
                self._producer.produce(
                    self._topic,
                    value=payload,
                    callback=self._on_delivery,
                )
                sent += 1
            except BufferError:
                # librdkafka's local queue is full. Keep the unsent tail in the
                # application buffer for the next period/tick instead of blocking.
                remaining = batch[index:]
                self._buffer.extendleft(reversed(remaining))
                self._batch_started_at = self._clock()
                break
            except Exception:
                self._produce_failures += 1
                logger.exception("Failed to enqueue an error event to Kafka")

        try:
            # Non-blocking poll serves delivery callbacks and keeps the local
            # queue moving without waiting for broker acknowledgements.
            self._producer.poll(0)
        except Exception:
            logger.exception("Kafka producer poll failed")

        return sent

    def _on_delivery(self, err: Any, _msg: Any) -> None:
        if err is not None:
            self._delivery_failures += 1
        else:
            self._delivered += 1

    def flush(self) -> int:
        """Send buffered events and wait for queued Kafka messages.

        Returns the number of messages still queued in librdkafka when the
        flush timeout expired (0 means everything was acknowledged).
        """
        with self._lock:
            self._flush_locked()

        try:
            remaining = self._producer.flush(self._flush_timeout)
            self._producer.poll(0)
        except Exception:
            logger.exception("Failed to flush Kafka error logger")
            return -1

        if remaining:
            logger.warning(
                "Kafka error logger flush timed out with %d message(s) still queued",
                remaining,
            )
        return int(remaining)

    def close(self) -> dict[str, Any]:
        """Stop the timer, flush everything, and return final counters."""
        self._stop_event.set()
        thread = self._flusher_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=min(5.0, max(0.5, self._flush_interval + 0.5)))

        with self._lock:
            if self._closed:
                already_closed = True
            else:
                already_closed = False
                self._flush_locked()
                self._closed = True

        if already_closed:
            return self.stats()

        remaining = -1
        try:
            remaining = int(self._producer.flush(self._flush_timeout))
            self._producer.poll(0)
        except Exception:
            logger.exception("Failed to flush Kafka error logger during close")

        summary = self.stats()
        summary["remaining_in_producer"] = remaining
        logger.info(
            "Kafka error logger closed: enqueued=%d delivered=%d dropped=%d "
            "produce_failures=%d delivery_failures=%d remaining=%s",
            summary["enqueued"],
            summary["delivered"],
            summary["dropped"],
            summary["produce_failures"],
            summary["delivery_failures"],
            summary["remaining_in_producer"],
        )
        return summary

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enqueued": self._enqueued,
                "buffered": len(self._buffer),
                "dropped": self._dropped,
                "produce_failures": self._produce_failures,
                "delivered": self._delivered,
                "delivery_failures": self._delivery_failures,
            }
