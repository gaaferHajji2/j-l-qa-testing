"""Elasticsearch writer for error-only Locust logs."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Iterable, Mapping

from elasticsearch import ApiError, Elasticsearch, helpers

from config import Settings

logger = logging.getLogger(__name__)


class ElasticsearchBulkError(RuntimeError):
    """Raised when one or more documents were rejected by Elasticsearch."""


class ElasticsearchClient:
    """Sets up the index template/index and bulk-indexes error documents."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.index_name = settings.es_index
        self.template_name = settings.es_index_template_name

        client_kwargs: dict[str, Any] = {
            "hosts": [settings.es_url],
            "verify_certs": settings.es_verify_certs,
            "ssl_show_warn": False,
            "request_timeout": settings.es_request_timeout_seconds,
            "max_retries": settings.es_max_retries,
            "retry_on_timeout": True,
        }
        if settings.es_api_key:
            client_kwargs["api_key"] = settings.es_api_key
        elif settings.es_username:
            client_kwargs["basic_auth"] = (settings.es_username, settings.es_password)

        self.client = Elasticsearch(**client_kwargs)

    def ensure_index_template(self) -> None:
        """Create or update the composable index template from JSON."""
        template_path = Path(self._settings.es_index_template_path)
        template_file = json.loads(template_path.read_text(encoding="utf-8"))
        template_body = template_file.get("template")
        if not isinstance(template_body, dict):
            raise ValueError(f"Index template file {template_path} has no 'template' object")

        # Use a wildcard so a future date-suffixed index (e.g.
        # locust-error-logs-2026.12) inherits the same strict mapping.
        index_pattern = f"{self.index_name}*"
        self.client.indices.put_index_template(
            name=self.template_name,
            index_patterns=[index_pattern],
            priority=int(template_file.get("priority", 200)),
            template=template_body,
            meta=template_file.get("_meta"),
        )
        logger.info(
            "Ensured Elasticsearch index template %r for pattern %r",
            self.template_name,
            index_pattern,
        )

    def ensure_index(self) -> None:
        """Create the configured index if it does not exist yet.

        The index template must be installed first so the new index receives the
        explicit mapping and settings.
        """
        if self.client.indices.exists(index=self.index_name):
            logger.info("Elasticsearch index %r already exists", self.index_name)
            return

        try:
            self.client.indices.create(index=self.index_name)
            logger.info("Created Elasticsearch index %r from template", self.index_name)
        except ApiError as exc:
            # Two consumer processes may race on first startup.
            if getattr(exc, "status_code", None) in {400, 409} and (
                "resource_already_exists_exception" in str(exc).lower()
            ):
                logger.info("Elasticsearch index %r was created concurrently", self.index_name)
                return
            raise

    def ensure_ready(self) -> None:
        self.ensure_index_template()
        self.ensure_index()

    def bulk_index(self, documents: Iterable[Mapping[str, Any]]) -> int:
        """Index a batch of error documents with idempotent ``event_id`` keys.

        Raises ``ElasticsearchBulkError`` when any document failed. The consumer
        keeps the Kafka batch uncommitted and retries it; because ``event_id``
        is used as the Elasticsearch ``_id``, a retry overwrites successfully
        written documents instead of creating duplicates.
        """
        docs = list(documents)
        if not docs:
            return 0

        actions: list[dict[str, Any]] = []
        for doc in docs:
            action: dict[str, Any] = {
                "_op_type": "index",
                "_index": self.index_name,
                "_source": dict(doc),
            }
            event_id = doc.get("event_id")
            if event_id:
                action["_id"] = str(event_id)
            actions.append(action)

        successful, errors = helpers.bulk(
            self.client,
            actions,
            stats_only=False,
            raise_on_error=False,
            raise_on_exception=False,
            max_retries=max(0, self._settings.es_max_retries),
            initial_backoff=0.5,
            max_backoff=5.0,
            chunk_size=len(actions),
        )

        if errors:
            first_error = str(errors[0])[:500]
            raise ElasticsearchBulkError(
                f"Elasticsearch indexed {successful}/{len(actions)} documents; "
                f"{len(errors)} failed; first error: {first_error}"
            )

        logger.info("Bulk indexed %d error log document(s) into %r", successful, self.index_name)
        return int(successful)

    def close(self) -> None:
        self.client.close()
        logger.info("Elasticsearch connection closed")
