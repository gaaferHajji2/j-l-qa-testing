"""Locust performance test that sends *only errors* to Kafka.

The Locust process never talks to Elasticsearch. Failed requests are serialized
and buffered in memory, then produced asynchronously to Kafka. A separate
process (``kafka_consumer.py``) bulk-indexes them into Elasticsearch.
"""
from __future__ import annotations

import logging
import random
import threading
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from locust import HttpUser, between, events, tag, task

from config import get_settings
from kafka_error_logger import KafkaErrorLogger

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

_error_logger: KafkaErrorLogger | None = None
_error_logger_lock = threading.Lock()
_error_logger_unavailable = False
_run_id = settings.test_run_id
_runtime_target_host = settings.target_host


def _new_run_id() -> str:
    return "run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def build_error_event(
    *,
    request_type: str,
    name: str,
    response_time: float,
    response_length: int,
    exception: BaseException | None,
    response: Any = None,
    url: str | None = None,
    run_id: str | None = None,
    target_host: str | None = None,
) -> dict[str, Any] | None:
    """Build an Elasticsearch document for a failed request, or ``None``.

    In Locust 2.x a failed request (including a manual ``response.failure(...)``)
    is reported with ``exception`` set. A request explicitly marked successful
    with ``response.success()`` has ``exception=None`` even if the HTTP status is
    4xx/5xx, so ``exception`` is the reliable error-only signal.
    """
    if exception is None:
        return None

    now = datetime.now(timezone.utc)
    message = str(exception).strip() or repr(exception)
    max_chars = settings.error_log_message_max_chars
    if len(message) > max_chars:
        message = message[: max_chars - 3] + "..."

    event: dict[str, Any] = {
        "@timestamp": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "event_id": uuid4().hex,
        "test_run_id": run_id or settings.test_run_id or "local",
        "test_name": settings.test_name,
        "environment": settings.environment,
        "target_host": target_host or settings.target_host,
        "request_type": str(request_type),
        "request_name": str(name),
        "response_time_ms": round(float(response_time), 3),
        "response_length_bytes": int(response_length or 0),
        "error_type": type(exception).__name__,
        "error_message": message,
    }

    status_code = getattr(response, "status_code", None)
    if status_code is not None:
        try:
            event["status_code"] = int(status_code)
        except (TypeError, ValueError):
            pass

    resolved_url = url or getattr(response, "url", None)
    if resolved_url:
        event["url"] = str(resolved_url)

    return event


def _get_error_logger() -> KafkaErrorLogger | None:
    global _error_logger, _error_logger_unavailable

    if _error_logger is not None:
        return _error_logger
    if _error_logger_unavailable:
        return None

    with _error_logger_lock:
        if _error_logger is not None:
            return _error_logger
        if _error_logger_unavailable:
            return None
        try:
            _error_logger = KafkaErrorLogger(settings)
        except Exception:
            # An observability outage must never stop the load test.
            _error_logger_unavailable = True
            logger.exception(
                "Could not initialize Kafka error logger; the load test will continue "
                "without error logging"
            )
            return None

    logger.info(
        "Kafka error logger initialized (topic=%s, batch=%d, flush_interval=%.1fs)",
        settings.kafka_topic,
        settings.error_log_batch_size,
        settings.error_log_flush_interval_seconds,
    )
    return _error_logger


@events.init.add_listener
def on_locust_init(environment: Any, **_kwargs: Any) -> None:
    global _run_id, _runtime_target_host
    if not _run_id:
        _run_id = _new_run_id()
    if getattr(environment, "host", None):
        # --host on the command line overrides TARGET_HOST.
        _runtime_target_host = str(environment.host)
    logger.info(
        "Error logging configured: run_id=%s target=%s environment=%s",
        _run_id,
        _runtime_target_host,
        settings.environment,
    )


@events.request.add_listener
def on_request(
    request_type: str,
    name: str,
    response_time: float,
    response_length: int,
    exception: BaseException | None,
    response: Any = None,
    url: str | None = None,
    **_kwargs: Any,
) -> None:
    """Forward failed requests only; successful requests are ignored."""
    if exception is None:
        return

    try:
        event_document = build_error_event(
            request_type=request_type,
            name=name,
            response_time=response_time,
            response_length=response_length,
            exception=exception,
            response=response,
            url=url,
            run_id=_run_id,
            target_host=_runtime_target_host,
        )
        if event_document is None:
            return
        error_logger = _get_error_logger()
        if error_logger is not None:
            error_logger.log_error(event_document)
    except Exception:
        # Logging must never affect request timing or test correctness.
        logger.exception("Unexpected error while queueing an error event to Kafka")


@events.test_stop.add_listener
def on_test_stop(environment: Any, **_kwargs: Any) -> None:
    if _error_logger is not None:
        try:
            _error_logger.flush()
        except Exception:
            logger.exception("Failed to flush buffered error logs at test_stop")


@events.quitting.add_listener
def on_quitting(environment: Any, **_kwargs: Any) -> None:
    global _error_logger
    with _error_logger_lock:
        error_logger = _error_logger
        _error_logger = None

    if error_logger is not None:
        try:
            error_logger.close()
        except Exception:
            logger.exception("Failed to close Kafka error logger at quitting")


class DemoApiUser(HttpUser):
    """Small demo workload with human-like pauses and one intentional failure."""

    host = settings.target_host
    wait_time = between(
        settings.user_wait_min_seconds,
        settings.user_wait_max_seconds,
    )

    @task(10)
    def browse_landing_page(self) -> None:
        self.client.get("/", name="GET /")

    @task(6)
    def read_json_resource(self) -> None:
        self.client.get("/get", name="GET /get")

    @task(2)
    def submit_json(self) -> None:
        payload = {
            "item_id": random.randint(1, 1000),
            "quantity": random.randint(1, 5),
        }
        self.client.post("/post", json=payload, name="POST /post")

    @tag("injected-error")
    @task(1)
    def trigger_server_error(self) -> None:
        # Intentional failure endpoint to verify the Kafka -> ES pipeline.
        # Exclude it for a clean run with: locust --exclude-tags injected-error
        self.client.get("/status/500", name="GET /status/500")
