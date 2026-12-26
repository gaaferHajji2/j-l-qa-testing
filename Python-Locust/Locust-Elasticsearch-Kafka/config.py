"""Environment-driven configuration shared by Locust, the producer, and the consumer.

All settings are read once from environment variables (or the local ``.env``
file) and validated before the test or consumer starts.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)


class ConfigurationError(ValueError):
    """Raised when an environment variable has an invalid value."""


def _env_str(name: str, default: str) -> str:
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    return value if value else default


def _env_secret(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return default if value is None else value


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer, got {raw!r}") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number, got {raw!r}") from exc


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} must be true/false, got {raw!r}")


@dataclass(frozen=True)
class Settings:
    # Test / Locust settings
    target_host: str
    environment: str
    test_name: str
    test_run_id: str
    log_level: str
    user_wait_min_seconds: float
    user_wait_max_seconds: float

    # Kafka shared settings
    kafka_bootstrap_servers: str
    kafka_topic: str
    kafka_security_protocol: str
    kafka_sasl_mechanism: str
    kafka_sasl_username: str
    kafka_sasl_password: str
    kafka_ssl_ca_location: str

    # Kafka producer settings (inside Locust)
    kafka_producer_client_id: str
    kafka_acks: str
    kafka_linger_ms: int
    kafka_batch_num_messages: int
    kafka_compression_type: str
    kafka_queue_max_messages: int
    kafka_message_timeout_ms: int
    kafka_flush_timeout_seconds: float

    # Error logger batching settings (inside Locust)
    error_log_batch_size: int
    error_log_flush_interval_seconds: float
    error_log_max_buffered_messages: int
    error_log_message_max_chars: int

    # Kafka consumer settings (separate process)
    kafka_consumer_client_id: str
    kafka_consumer_group_id: str
    kafka_auto_offset_reset: str
    kafka_consumer_batch_size: int
    kafka_consumer_flush_interval_seconds: float
    kafka_consumer_poll_timeout_seconds: float
    kafka_consumer_retry_backoff_seconds: float

    # Elasticsearch settings
    es_url: str
    es_username: str
    es_password: str
    es_api_key: str
    es_index: str
    es_index_template_name: str
    es_index_template_path: Path
    es_verify_certs: bool
    es_request_timeout_seconds: float
    es_max_retries: int


def _resolve_template_path(raw_path: str) -> Path:
    path = Path(raw_path).expanduser()
    return path if path.is_absolute() else BASE_DIR / path


def _build_settings() -> Settings:
    template_path_raw = _env_str("ELASTICSEARCH_INDEX_TEMPLATE_PATH", "index_template.json")

    settings = Settings(
        target_host=_env_str("TARGET_HOST", "https://httpbin.org"),
        environment=_env_str("TEST_ENVIRONMENT", "local"),
        test_name=_env_str("TEST_NAME", "locust-error-pipeline-demo"),
        test_run_id=_env_str("TEST_RUN_ID", ""),
        log_level=_env_str("LOG_LEVEL", "INFO"),
        user_wait_min_seconds=_env_float("LOCUST_MIN_WAIT_SECONDS", 1.0),
        user_wait_max_seconds=_env_float("LOCUST_MAX_WAIT_SECONDS", 4.0),
        kafka_bootstrap_servers=_env_str("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        kafka_topic=_env_str("KAFKA_TOPIC", "locust-error-logs"),
        kafka_security_protocol=_env_str("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT").upper(),
        kafka_sasl_mechanism=_env_str("KAFKA_SASL_MECHANISM", "PLAIN").upper(),
        kafka_sasl_username=_env_str("KAFKA_SASL_USERNAME", ""),
        kafka_sasl_password=_env_secret("KAFKA_SASL_PASSWORD", ""),
        kafka_ssl_ca_location=_env_str("KAFKA_SSL_CA_LOCATION", ""),
        kafka_producer_client_id=_env_str("KAFKA_PRODUCER_CLIENT_ID", "locust-error-producer"),
        kafka_acks=_env_str("KAFKA_ACKS", "1"),
        kafka_linger_ms=_env_int("KAFKA_LINGER_MS", 50),
        kafka_batch_num_messages=_env_int("KAFKA_BATCH_NUM_MESSAGES", 1000),
        kafka_compression_type=_env_str("KAFKA_COMPRESSION_TYPE", "lz4"),
        kafka_queue_max_messages=_env_int("KAFKA_QUEUE_MAX_MESSAGES", 100_000),
        kafka_message_timeout_ms=_env_int("KAFKA_MESSAGE_TIMEOUT_MS", 30_000),
        kafka_flush_timeout_seconds=_env_float("KAFKA_FLUSH_TIMEOUT_SECONDS", 10.0),
        error_log_batch_size=_env_int("ERROR_LOG_BATCH_SIZE", 100),
        error_log_flush_interval_seconds=_env_float("ERROR_LOG_FLUSH_INTERVAL_SECONDS", 5.0),
        error_log_max_buffered_messages=_env_int("ERROR_LOG_MAX_BUFFERED_MESSAGES", 5000),
        error_log_message_max_chars=_env_int("ERROR_LOG_MESSAGE_MAX_CHARS", 1000),
        kafka_consumer_client_id=_env_str("KAFKA_CONSUMER_CLIENT_ID", "locust-error-consumer"),
        kafka_consumer_group_id=_env_str("KAFKA_CONSUMER_GROUP_ID", "locust-error-log-writer"),
        kafka_auto_offset_reset=_env_str("KAFKA_AUTO_OFFSET_RESET", "earliest"),
        kafka_consumer_batch_size=_env_int("KAFKA_CONSUMER_BATCH_SIZE", 200),
        kafka_consumer_flush_interval_seconds=_env_float(
            "KAFKA_CONSUMER_FLUSH_INTERVAL_SECONDS", 2.0
        ),
        kafka_consumer_poll_timeout_seconds=_env_float(
            "KAFKA_CONSUMER_POLL_TIMEOUT_SECONDS", 0.5
        ),
        kafka_consumer_retry_backoff_seconds=_env_float(
            "KAFKA_CONSUMER_RETRY_BACKOFF_SECONDS", 2.0
        ),
        es_url=_env_str("ELASTICSEARCH_URL", "https://localhost:9200"),
        es_username=_env_str("ELASTICSEARCH_USERNAME", "elastic"),
        es_password=_env_secret("ELASTICSEARCH_PASSWORD", ""),
        es_api_key=_env_str("ELASTICSEARCH_API_KEY", ""),
        es_index=_env_str("ELASTICSEARCH_INDEX", "locust-error-logs"),
        es_index_template_name=_env_str(
            "ELASTICSEARCH_INDEX_TEMPLATE_NAME", "locust-error-logs-template"
        ),
        es_index_template_path=_resolve_template_path(template_path_raw),
        es_verify_certs=_env_bool("ELASTICSEARCH_VERIFY_CERTS", False),
        es_request_timeout_seconds=_env_float("ELASTICSEARCH_REQUEST_TIMEOUT_SECONDS", 10.0),
        es_max_retries=_env_int("ELASTICSEARCH_MAX_RETRIES", 3),
    )

    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    if not settings.target_host:
        raise ConfigurationError("TARGET_HOST must not be empty")
    if not settings.kafka_bootstrap_servers:
        raise ConfigurationError("KAFKA_BOOTSTRAP_SERVERS must not be empty")
    if not settings.kafka_topic:
        raise ConfigurationError("KAFKA_TOPIC must not be empty")

    allowed_protocols = {"PLAINTEXT", "SSL", "SASL_PLAINTEXT", "SASL_SSL"}
    if settings.kafka_security_protocol not in allowed_protocols:
        raise ConfigurationError(
            "KAFKA_SECURITY_PROTOCOL must be one of " + ", ".join(sorted(allowed_protocols))
        )
    if settings.kafka_security_protocol.startswith("SASL"):
        if not settings.kafka_sasl_username or not settings.kafka_sasl_password:
            raise ConfigurationError(
                "SASL authentication requires KAFKA_SASL_USERNAME and KAFKA_SASL_PASSWORD"
            )
    if settings.kafka_security_protocol in {"SSL", "SASL_SSL"}:
        if settings.kafka_ssl_ca_location and not Path(settings.kafka_ssl_ca_location).is_file():
            raise ConfigurationError(
                f"KAFKA_SSL_CA_LOCATION does not point to a file: {settings.kafka_ssl_ca_location}"
            )

    if settings.kafka_linger_ms < 0:
        raise ConfigurationError("KAFKA_LINGER_MS must be >= 0")
    if settings.kafka_batch_num_messages < 1:
        raise ConfigurationError("KAFKA_BATCH_NUM_MESSAGES must be >= 1")
    if settings.kafka_queue_max_messages < 1:
        raise ConfigurationError("KAFKA_QUEUE_MAX_MESSAGES must be >= 1")
    if settings.kafka_message_timeout_ms < 1:
        raise ConfigurationError("KAFKA_MESSAGE_TIMEOUT_MS must be >= 1")
    if settings.kafka_flush_timeout_seconds <= 0:
        raise ConfigurationError("KAFKA_FLUSH_TIMEOUT_SECONDS must be > 0")

    if settings.error_log_batch_size < 1:
        raise ConfigurationError("ERROR_LOG_BATCH_SIZE must be >= 1")
    if settings.error_log_flush_interval_seconds <= 0:
        raise ConfigurationError("ERROR_LOG_FLUSH_INTERVAL_SECONDS must be > 0")
    if settings.error_log_max_buffered_messages < settings.error_log_batch_size:
        raise ConfigurationError(
            "ERROR_LOG_MAX_BUFFERED_MESSAGES must be >= ERROR_LOG_BATCH_SIZE"
        )
    if settings.error_log_message_max_chars < 1:
        raise ConfigurationError("ERROR_LOG_MESSAGE_MAX_CHARS must be >= 1")

    if settings.kafka_consumer_batch_size < 1:
        raise ConfigurationError("KAFKA_CONSUMER_BATCH_SIZE must be >= 1")
    if settings.kafka_consumer_flush_interval_seconds <= 0:
        raise ConfigurationError("KAFKA_CONSUMER_FLUSH_INTERVAL_SECONDS must be > 0")
    if settings.kafka_consumer_poll_timeout_seconds <= 0:
        raise ConfigurationError("KAFKA_CONSUMER_POLL_TIMEOUT_SECONDS must be > 0")
    if settings.kafka_consumer_retry_backoff_seconds < 0:
        raise ConfigurationError("KAFKA_CONSUMER_RETRY_BACKOFF_SECONDS must be >= 0")
    if settings.kafka_auto_offset_reset not in {"earliest", "latest", "error"}:
        raise ConfigurationError(
            "KAFKA_AUTO_OFFSET_RESET must be earliest, latest, or error"
        )

    if not settings.es_url:
        raise ConfigurationError("ELASTICSEARCH_URL must not be empty")
    if not settings.es_index:
        raise ConfigurationError("ELASTICSEARCH_INDEX must not be empty")
    if not settings.es_index_template_name:
        raise ConfigurationError("ELASTICSEARCH_INDEX_TEMPLATE_NAME must not be empty")
    if not settings.es_index_template_path.is_file():
        raise ConfigurationError(
            f"Elasticsearch index template file not found: {settings.es_index_template_path}"
        )
    if settings.es_request_timeout_seconds <= 0:
        raise ConfigurationError("ELASTICSEARCH_REQUEST_TIMEOUT_SECONDS must be > 0")
    if settings.es_max_retries < 0:
        raise ConfigurationError("ELASTICSEARCH_MAX_RETRIES must be >= 0")

    if settings.user_wait_min_seconds < 0 or settings.user_wait_max_seconds < 0:
        raise ConfigurationError("LOCUST wait time values must be >= 0")
    if settings.user_wait_min_seconds > settings.user_wait_max_seconds:
        raise ConfigurationError(
            "LOCUST_MIN_WAIT_SECONDS must be <= LOCUST_MAX_WAIT_SECONDS"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the validated settings singleton for this process."""
    return _build_settings()


def _kafka_common_config(settings: Settings) -> dict[str, Any]:
    config: dict[str, Any] = {
        "bootstrap.servers": settings.kafka_bootstrap_servers,
        "security.protocol": settings.kafka_security_protocol,
    }
    if settings.kafka_security_protocol.startswith("SASL"):
        config["sasl.mechanisms"] = settings.kafka_sasl_mechanism
        config["sasl.username"] = settings.kafka_sasl_username
        config["sasl.password"] = settings.kafka_sasl_password
    if settings.kafka_security_protocol in {"SSL", "SASL_SSL"} and settings.kafka_ssl_ca_location:
        config["ssl.ca.location"] = settings.kafka_ssl_ca_location
    return config


def build_kafka_producer_config(settings: Settings) -> dict[str, Any]:
    """Build the ``confluent-kafka`` Producer configuration."""
    config = _kafka_common_config(settings)
    config.update(
        {
            "client.id": settings.kafka_producer_client_id,
            "acks": settings.kafka_acks,
            # librdkafka still batches at the protocol level; the application
            # buffer decides when this producer is called at all.
            "linger.ms": settings.kafka_linger_ms,
            "batch.num.messages": settings.kafka_batch_num_messages,
            "compression.type": settings.kafka_compression_type,
            "queue.buffering.max.messages": settings.kafka_queue_max_messages,
            "message.timeout.ms": settings.kafka_message_timeout_ms,
        }
    )
    return config


def build_kafka_consumer_config(settings: Settings) -> dict[str, Any]:
    """Build the ``confluent-kafka`` Consumer configuration."""
    config = _kafka_common_config(settings)
    config.update(
        {
            "client.id": settings.kafka_consumer_client_id,
            "group.id": settings.kafka_consumer_group_id,
            "auto.offset.reset": settings.kafka_auto_offset_reset,
            # Offsets are committed only after Elasticsearch accepts the batch.
            "enable.auto.commit": False,
            "enable.partition.eof": False,
        }
    )
    return config
