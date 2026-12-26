# Locust -> Kafka -> Elasticsearch (error-only logging)

A small performance-testing example that:

1. Generates HTTP load with **Python + Locust**.
2. Captures **only failed requests** (exceptions, HTTP 4xx/5xx, `response.failure()`).
3. Buffers failures and sends them asynchronously to **Kafka** (the Locust process never talks to Elasticsearch).
4. Runs a **separate Kafka consumer** that batches messages and bulk-indexes them into **Elasticsearch**.
5. Installs a strict **Elasticsearch index template/mapping** (`index_template.json`) so test data cannot create mapping explosions.
6. Flushes on **time OR count** thresholds on both sides, controlled entirely by environment variables.

## Flow

```
Locust worker(s)                         Separate process
-----------------                        ----------------
failed request
  -> build_error_event()                 kafka_consumer.py
  -> in-memory buffer (count/time)         -> consume batch (count/time)
  -> Kafka Producer.produce()              -> Elasticsearch helpers.bulk()
  -> Kafka topic                           -> commit offsets AFTER ES succeeds
```

Successes stay in Locust's own statistics; they are never sent to Kafka or Elasticsearch.

## Files

| File | Purpose |
| --- | --- |
| `config.py` | Reads and validates all env vars; builds Kafka producer/consumer configs. |
| `locustfile.py` | Demo Locust user, error-only `request` listener, buffering/flush hooks, safe shutdown. |
| `kafka_error_logger.py` | Bounded, buffered, non-blocking Kafka producer with background time flush and stats. |
| `kafka_consumer.py` | Standalone consumer: batch poll -> ES bulk -> manual offset commit, retries, graceful shutdown. |
| `elasticsearch_client.py` | Creates/applies the index template and index; idempotent bulk indexing. |
| `index_template.json` | Composable index template containing the strict mapping and index settings. |
| `.env.example` | Every configuration option with defaults and comments. |
| `requirements.txt` | Python dependencies. |

## Setup

Run from this directory (`Python-Locust/Locust-Elasticsearch-Kafka`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# edit .env with your Kafka and Elasticsearch endpoints
```

For Linux/macOS:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Prerequisites:

- A reachable Kafka broker (or cluster). The default topic is `locust-error-logs`; create it on brokers where auto-topic creation is disabled:
  ```bash
  kafka-topics.sh --create --topic locust-error-logs \
    --bootstrap-server localhost:9092 --partitions 3 --replication-factor 1
  ```
- A reachable Elasticsearch 8.x/9.x endpoint. The consumer creates the index template on startup.

## Run

Start the consumer **in its own terminal** first:

```powershell
python kafka_consumer.py
```

Then run Locust from this directory. `TARGET_HOST` in `.env` sets the default host; `--host` overrides it.

```powershell
# Headless smoke run
locust -f locustfile.py --headless -u 10 -r 2 -t 1m

# Or with the Locust web UI (http://localhost:8089)
locust -f locustfile.py

# Clean run without the intentional /status/500 demo task
locust -f locustfile.py --headless -u 10 -r 2 -t 1m --exclude-tags injected-error
```

The demo targets `https://httpbin.org`. It sends mostly successful traffic and one low-weight `GET /status/500` task (tagged `injected-error`) so you can verify the pipeline end to end. Replace the tasks with your real application endpoints.

Verify documents in Elasticsearch:

```http
GET locust-error-logs/_search
{
  "query": { "term": { "test_run_id": "your-run-id" } },
  "sort": [{ "@timestamp": "desc" }]
}
```

## How error-only logging works

- The Locust `request` event fires for every request. `on_request()` returns immediately when `exception is None`, so successful requests do no logging work.
- In Locust 2.x, HTTP 4xx/5xx, connection errors, and manual `response.failure(...)` all report a non-`None` `exception`. A request explicitly marked with `response.success()` has `exception=None` and is intentionally not logged.
- No request/response bodies are stored. `error_message` is truncated to `ERROR_LOG_MESSAGE_MAX_CHARS`; `url` is stored as a keyword with `ignore_above: 2048`.
- Kafka or logger errors are caught so logging can never fail a Locust request.

## Batching and efficiency

Both sides flush when **either** condition is met first:

| Side | Count threshold | Time threshold | Overflow / retry behavior |
| --- | --- | --- | --- |
| Locust producer | `ERROR_LOG_BATCH_SIZE` (default 100) | `ERROR_LOG_FLUSH_INTERVAL_SECONDS` (default 5s) | Buffer capped at `ERROR_LOG_MAX_BUFFERED_MESSAGES`; new errors are dropped and counted rather than blocking load generation. `log_error()` only serializes and buffers; Kafka `produce()` is asynchronous. |
| Kafka consumer | `KAFKA_CONSUMER_BATCH_SIZE` (default 200) | `KAFKA_CONSUMER_FLUSH_INTERVAL_SECONDS` (default 2s) | Failed ES batches are retained and retried with backoff; offsets are not committed until ES accepts the batch. |

Additional details:

- The producer has a daemon timer thread that sends a partial batch after the flush interval even if no new errors arrive.
- librdkafka adds its own batching/compression (`KAFKA_LINGER_MS`, `KAFKA_BATCH_NUM_MESSAGES`, `KAFKA_COMPRESSION_TYPE=lz4`), which adds negligible delay on top of the application buffer.
- `test_stop` flushes buffered errors to Kafka; `quitting`/Ctrl+C stops the timer, flushes, and logs final counters (`enqueued`, `delivered`, `dropped`, delivery failures).
- Consumer offsets use `enable.auto.commit=False`. ES documents use `event_id` as `_id`, so retries/redeliveries are idempotent (no duplicates).
- Malformed Kafka messages are logged and skipped, and their offsets are committed with the batch.
- The consumer handles `SIGINT`/`SIGTERM`: it tries up to three final flushes, then closes; unflushed offsets remain uncommitted for redelivery.

## Configuration highlights (see `.env.example` for all)

- **Locust/target:** `TARGET_HOST`, `TEST_NAME`, `TEST_ENVIRONMENT`, `TEST_RUN_ID`, `LOCUST_MIN_WAIT_SECONDS`, `LOCUST_MAX_WAIT_SECONDS`.
- **Kafka connection:** `KAFKA_BOOTSTRAP_SERVERS`, `KAFKA_TOPIC`, `KAFKA_SECURITY_PROTOCOL`, optional SASL/SSL settings.
- **Kafka producer:** `KAFKA_ACKS`, `KAFKA_LINGER_MS`, `KAFKA_COMPRESSION_TYPE`, queue/timeout settings.
- **Producer batching:** `ERROR_LOG_BATCH_SIZE`, `ERROR_LOG_FLUSH_INTERVAL_SECONDS`, `ERROR_LOG_MAX_BUFFERED_MESSAGES`.
- **Consumer:** `KAFKA_CONSUMER_GROUP_ID`, `KAFKA_CONSUMER_BATCH_SIZE`, `KAFKA_CONSUMER_FLUSH_INTERVAL_SECONDS`, retry backoff.
- **Elasticsearch:** `ELASTICSEARCH_URL`, `ELASTICSEARCH_USERNAME`/`ELASTICSEARCH_PASSWORD` or `ELASTICSEARCH_API_KEY`, `ELASTICSEARCH_INDEX`, template name/path, TLS verification, timeout, retries.

Set `TEST_RUN_ID` explicitly when running distributed Locust (`--master` / `--worker`) so every worker tags its errors with the same run id.

## Elasticsearch mapping

`index_template.json` is a composable index template. On consumer startup `ensure_index_template()` applies it to `ELASTICSEARCH_INDEX*` (so future date-suffixed indices inherit it), then `ensure_index()` creates the configured index if missing.

- `dynamic: "strict"` rejects unknown fields instead of letting test runs create arbitrary mappings.
- `@timestamp` is mapped as `date`; `status_code` as `integer`; `response_time_ms` as `float`; `response_length_bytes` as `long`; ids/types/names/URLs as `keyword`; `error_message` as `text` with an exact-match `.keyword` subfield.
- Index settings start small (`1` shard, `0` replicas, `refresh_interval: 5s`). Change them in `index_template.json`/ILM for production.
- Template changes do **not** update an existing index's mapping. For a mapping change in a local environment, delete the old index (or reindex into a new index name) and restart the consumer.

## Suggested improvements for more realistic and efficient testing

Already included: weighted task mix, randomized think time, persistent HTTP session per user, error-only hot path, async Kafka produce, count/time batching, bounded memory with drop accounting, idempotent ES writes, manual offset commits, graceful shutdown, configurable TLS/SASL.

Next steps for a production-grade test:

1. **Model real user journeys** with `TaskSet`/`SequentialTaskSet` and realistic weighted mixes, per-user cookies/tokens, and varied payloads. Keep think times human-like (e.g., lognormal or between-task pauses, not zero) and avoid all users firing in lockstep.
2. **Inject realistic failures** (404/409/429/5xx, slow responses, connection resets) at controlled rates/tags instead of always hitting one 500 endpoint.
3. **Run a baseline without error logging** and compare p95/p99 latency. Error logging should be a passive observer; watch `dropped` and delivery-failure counters.
4. **Scale out safely:** use more Kafka partitions for higher error throughput, run multiple consumer instances in the same group, and add dead-letter handling for permanently rejected messages (e.g., ES 400 mapping/validation errors).
5. **Protect sensitive data:** URLs/query strings can contain tokens or PII; sanitize/redact them or omit `url` before producing. Avoid storing cookies, auth headers, or response bodies.
6. **Operate the pipeline:** add Kafka topic retention/cleanup policy, Elasticsearch ILM/rollover and monitoring (lag, batch latency, ES bulk rejections), and a local fallback or circuit breaker for prolonged Kafka outages.
7. **Scale Locust** with `--processes` or distributed workers, and use `TEST_RUN_ID` plus `test_name`/`environment` to filter runs in Kibana. For very high error volumes, consider pooled/async HTTP clients or a faster serializer (`orjson`/`msgspec`) only after measuring actual logging overhead.
