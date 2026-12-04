# Implementation Plan: URL Shortener

Based on [Design.MD](./Design.MD).

## Scope

- Python 3.12, FastAPI, pytest.
- Two separate top-level apps, each run as its own server:

| App | Does | Storage and infrastructure | Port |
| --- | --- | --- | --- |
| `url_generation_service` | Creates short links, redirects, tracks clicks (including the click worker) | Cassandra, Redis, Kafka | 8000 |
| `key_service` | Fills the key pool and hands out keys | Postgres | 8001 |

- The apps are fully isolated. Each has its own dependencies, virtual environment, configuration, schema, `docker-compose.yml` and tests.
- No code is shared or imported between them. The only link is `POST /key` over HTTP.
- No test in one app needs the other app running. `url_generation_service` tests use a stub key client.
- Layering in each app: handler → service → repository interface. ID generator, key client, cache and event publisher are injected.
- There is no clock module. Code calls `datetime.now(timezone.utc)` directly. Where behaviour depends on elapsed time (Slice 5), `time.monotonic` is a constructor argument.
- There are no in-memory repositories. Unit tests use stubs built by factories in each app's `tests/factories.py`, added in the slice that first needs them.
- Custom alias, expiry and the idempotency key are not built.
- The API Gateway is not built. `url_generation_service` trusts the `X-User-Id` header.
- Dependencies are added, with pinned versions, in the first slice that needs them.

## Decisions to confirm

| # | Decision | Plan assumes |
| --- | --- | --- |
| D1 | Running Cassandra, Postgres, Redis and Kafka locally | One `docker-compose.yml` per app, each service added in the slice that first needs it |
| D2 | Status when `X-User-Id` is missing or not an integer | 400 `INVALID_REQUEST` |

## Schema

Cassandra, in `url_generation_service/db/schema.cql`:

```sql
CREATE TABLE IF NOT EXISTS urls_by_code (
    short_code  text PRIMARY KEY,
    external_id bigint,
    created_by  bigint,
    created_at  timestamp,
    long_url    text
);

CREATE TABLE IF NOT EXISTS url_clicks (
    url_id      bigint PRIMARY KEY,
    click_count counter
);
```

Postgres, in `key_service/db/schema.sql`:

```sql
CREATE TABLE IF NOT EXISTS keys (
    unique_key char(7) PRIMARY KEY,
    used       boolean NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_keys_unused ON keys (unique_key) WHERE used = FALSE;
```

- A claim marks 500 rows as used in one statement with `FOR UPDATE SKIP LOCKED`.
- Used rows are kept, so a key that was handed out is never generated again. `IF NOT EXISTS` on `urls_by_code` still rejects a reused code.

## Layout

All paths are relative to this project folder.

```
url_generation_service/
  requirements.txt  pytest.ini  docker-compose.yml  .gitignore
  app/
    main.py  config.py  id_generator.py  errors.py
    api/            handlers, request/response schemas, error mapping
    services/       business rules
    domain/         entities, validation
    repositories/   interfaces, Cassandra implementations
    clients/        key service client, cache, event publisher
    workers/        click worker
    jobs/           schema setup
  db/schema.cql
  tests/
    factories.py    stubs and builders for unit tests
    unit/           no external services
    integration/    needs this app's docker-compose services

key_service/
  requirements.txt  pytest.ini  docker-compose.yml  .gitignore
  app/
    main.py  config.py  errors.py
    api/            handlers, response schemas, error mapping
    services/       key buffer: batch claiming and hand-out
    domain/         key entity and generation
    repositories/   interface, Postgres implementation
    jobs/           schema setup, key population
  db/schema.sql
  scripts/          cron control for key population
  tests/
    factories.py
    unit/
    integration/
```

## Slices

| Slice | Delivers | Apps touched | Needs running |
| --- | --- | --- | --- |
| 1 | Project setup, both basic apps, database connections, worker heartbeat | Both | Cassandra, Postgres |
| 2 | Entities, schemas, ID generator, repositories | Both | Cassandra, Postgres |
| 3 | Key generation and `POST /api/url` | Both | Cassandra, Postgres |
| 4 | `GET /{shortCode}` with Redis cache | `url_generation_service` | Cassandra, Redis |
| 5 | Click tracking with Kafka and workers | `url_generation_service` | Cassandra, Redis, Kafka |

- Every slice ends with the full test suite of both apps passing. Run `pytest` inside each app folder.
- `pytest tests/unit` runs without external services. Integration tests use a separate test keyspace and test database.
- Commands under each app heading run from that app's folder, with its virtual environment active.
- File paths under each app heading are relative to that app's folder.
- Each test is one line with an ID, so it can be kept or dropped individually.

---

## Slice 1: Project setup and basic apps

**Scope:** Two apps that start, health checks, configuration, database connections, a background worker that logs heartbeats and a working test setup.

### `key_service`

**Files touched:** `requirements.txt`, `pytest.ini`, `.gitignore`, `docker-compose.yml`, `app/main.py`, `app/config.py`, `app/api/health.py`, `app/repositories/postgres_pool.py`, `tests/conftest.py`, `tests/unit/test_config.py`, `tests/integration/test_health.py`, `tests/integration/test_postgres_connection.py`

**Changes:**
- Folder structure and dependencies.
- Settings from environment variables: Postgres connection string.
- App factory `create_app`.
- `GET /health` returns 200 with `{"status": "ok"}`.
- Postgres connection pool opened at startup and closed at shutdown.

**Verify:**
- `python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- `docker compose up -d --wait postgres`
- `uvicorn app.main:create_app --factory --port 8001`
- `curl -i localhost:8001/health` returns 200.
- `pytest`

**Tests:**
- **T1.5** `GET /health` returns 200 with `{"status": "ok"}`.
- **T1.6** The pool connects to Postgres and runs a query.
- **T1.7** Settings load defaults and environment overrides.

### `url_generation_service`

**Files touched:** `requirements.txt`, `pytest.ini`, `.gitignore`, `docker-compose.yml`, `app/main.py`, `app/config.py`, `app/api/health.py`, `app/repositories/cassandra_session.py`, `app/workers/click_worker.py`, `tests/conftest.py`, `tests/unit/test_config.py`, `tests/unit/test_click_worker.py`, `tests/integration/test_health.py`, `tests/integration/test_cassandra_connection.py`

**Changes:**
- Folder structure and dependencies.
- Settings from environment variables: base URL, Cassandra hosts, keyspace, replication factor (default 2), `SNOWFLAKE_NODE_ID` (unique per running API instance), worker heartbeat interval (default 5 seconds), `NUM_WORKERS` (default 2).
- App factory `create_app`.
- `GET /api/health` returns 200 with `{"status": "ok"}`.
- Cassandra session opened at startup and closed at shutdown.
- Local Cassandra is a three node cluster (ports 9042, 9043, 9044), so data placement by partition key can be seen. With replication factor 2, each partition is on two of the three nodes.
- First, confirm the Cassandra Python driver connects on Python 3.12. It depends on an event loop library that may need extra setup.
- Click workers run separately from the API server. One command starts a single process with `NUM_WORKERS` worker threads. Each runs a task every interval. For now the task only logs a heartbeat.
- Every worker log line names its thread, `worker-1` to `worker-N`. This ID is only a log label, unrelated to `SNOWFLAKE_NODE_ID`.
- A task that raises is logged, and the worker carries on at the next interval.
- The workers stop cleanly on `SIGINT` or `SIGTERM`, without waiting for the interval to end. The stop event is injected, so the heartbeat test does not sleep.
- The worker needs no `SNOWFLAKE_NODE_ID` and no database connection in this slice.

**Verify:**
- `python3.12 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- `docker compose up -d --wait` starts the three nodes one after another. This takes about 4 minutes.
- `docker compose exec cassandra-1 nodetool status` shows three nodes as `UN`.
- `SNOWFLAKE_NODE_ID=1 uvicorn app.main:create_app --factory --port 8000`
- `curl -i localhost:8000/api/health` returns 200.
- `NUM_WORKERS=3 python -m app.workers.click_worker > click_worker.log 2>&1 &` starts three workers in the background.
- `tail -f click_worker.log` shows a new heartbeat from each worker every 5 seconds.
- `kill %1` stops them all.
- `pytest`

**Tests:**
- **T1.1** `GET /api/health` returns 200 with `{"status": "ok"}`.
- **T1.2** Settings load defaults and environment overrides.
- **T1.3** A missing or out-of-range `SNOWFLAKE_NODE_ID` (0 to 1023) fails at startup.
- **T1.4** The session connects to Cassandra and runs a query.
- **T1.8** A worker logs one heartbeat per interval.
- **T1.9** A stop signal ends all workers cleanly, including during a wait.
- **T1.10** A heartbeat interval of zero or less fails at startup.
- **T1.11** `NUM_WORKERS` defaults to 2, and zero, a negative or a non-integer fails at startup.
- **T1.12** Each worker logs heartbeats under its own ID.
- **T1.14** A failing task is logged, and the worker continues.
- **T1.15** The driver sees three Cassandra nodes and can query each one.

---

## Slice 2: Entities and data access

**Scope:** Domain models, schemas, ID generation and repositories. No new endpoints.

### `key_service`

**Files touched:** `db/schema.sql`, `app/jobs/apply_schema.py`, `app/domain/key.py`, `app/repositories/interfaces.py`, `app/repositories/postgres_key_repository.py`, `tests/conftest.py`, `tests/integration/test_key_repository.py`

**Changes, in build order:**

1. Entity: `Key`.
2. Schema file and setup script, safe to run twice.
3. Key repository, an interface and a Postgres implementation: add keys with `ON CONFLICT DO NOTHING`, claim a batch with `FOR UPDATE SKIP LOCKED`.
   - The claim picks rows in a materialized CTE, so one claim never updates more rows than the batch size.
4. Integration tests create and use a separate `key_service_test` database.

**Verify:**
- `python -m app.jobs.apply_schema`, run twice.
- `docker compose exec postgres psql -U postgres -d key_service -c '\d keys'` shows the table and partial index.
- `pytest`

**Tests** (concurrency test first):
- **T2.9** Concurrent claims against Postgres never return the same key.
- **T2.10** Adding a key twice stores it once, and does not reset a used key.
- **T2.11** A claim returns at most the batch size, a claimed key is not returned again, and an empty pool returns an empty batch.
- **T2.12** A claim marks its rows as used and keeps them.

### `url_generation_service`

**Files touched:** `requirements.txt`, `db/schema.cql`, `app/config.py`, `app/jobs/apply_schema.py`, `app/domain/url.py`, `app/errors.py`, `app/id_generator.py`, `app/repositories/interfaces.py`, `app/repositories/cassandra_session.py`, `app/repositories/cassandra_url_repository.py`, `app/repositories/cassandra_click_repository.py`, `tests/conftest.py`, `tests/unit/test_config.py`, `tests/unit/test_id_generator.py`, `tests/unit/test_url_repository_errors.py`, `tests/integration/test_url_repository.py`, `tests/integration/test_click_repository.py`

**Changes, in build order:**

1. Entity: `Url`. A click count is a plain integer.
2. Schema file and setup script, safe to run twice.
   - The script needs only the Cassandra settings, not `SNOWFLAKE_NODE_ID`.
   - The keyspace uses `NetworkTopologyStrategy` in `datacenter1`, and the session routes to that local datacenter.
3. Snowflake ID generator using the `snowflake-id` library (41 bits of timestamp, 10 bits of node ID, 12 bits of sequence), behind an interface:
   - The library is not thread safe, so the wrapper adds a lock.
   - The library returns no ID when the sequence runs out or the clock moves backwards. The wrapper waits and tries again, with an injected sleep.
   - The library reads the system clock directly, so tests control time by patching it.
   - A custom epoch is fixed in code. Changing it later can repeat IDs.
4. Repositories, each an interface and a Cassandra implementation. Reads use `LOCAL_ONE`. Writes use `LOCAL_QUORUM`, and the conditional insert uses `LOCAL_SERIAL`. With replication factor 2 this needs both replicas, so a write fails while either one is down.
   - URL: insert if the code is unused (reports whether it was applied), find by code. A timed out or unconfirmed insert raises `WriteOutcomeUnknown`. The driver does not retry either write. `created_at` is returned in UTC. Cassandra keeps milliseconds only.
   - Click: add a delta, read a count (0 if there is no row).
5. Integration tests drop and recreate a separate `url_shortener_test` keyspace.

**Verify:**
- `python -m app.jobs.apply_schema`, run twice.
- `docker compose exec cassandra-1 cqlsh -e 'DESCRIBE KEYSPACE url_shortener'` shows the two tables.
- `pytest`

**Tests:**

ID generator
- **T2.1** Concurrent generation yields unique IDs.
- **T2.2** IDs encode the current time and the node ID.
- **T2.3** Sequence exhaustion within one millisecond moves to the next millisecond.
- **T2.4** A clock moving backwards waits and never repeats an ID.

URL repository (concurrency test first)
- **T2.5** Concurrent inserts of one code apply at most once, and exactly once when no outcome is unknown.
- **T2.6** A rejected insert leaves the original row unchanged.
- **T2.7** Find returns the stored fields, and nothing for an unknown code.

Click repository
- **T2.8** Two deltas for one URL add up, and an unknown URL reads 0.

Settings
- **T2.14** Cassandra settings load without `SNOWFLAKE_NODE_ID`, and an invalid keyspace name fails.

Unconfirmed writes
- **T2.15** An unconfirmed insert raises `WriteOutcomeUnknown`, other errors are unchanged, and the driver does not retry the insert.

---

## Slice 3: Key generation and `POST /api/url`

**Scope:** Fill the key pool, serve keys and create short links end to end. `key_service` is built first.

### `key_service`

**Files touched:** `app/errors.py`, `app/jobs/populate_keys.py`, `app/domain/key.py`, `app/repositories/interfaces.py`, `app/repositories/postgres_key_repository.py`, `app/services/key_buffer.py`, `app/api/keys.py`, `app/api/schemas.py`, `app/api/errors.py`, `app/main.py`, `scripts/populate_keys_cron.sh`, `tests/factories.py`, `tests/unit/test_key_generation.py`, `tests/unit/test_key_buffer.py`, `tests/unit/test_populate_keys_cron.py`, `tests/integration/test_key_api.py`, `tests/integration/test_key_repository.py`

**Changes, in build order:**

1. Population job: adds exactly 100 new random 7 character base62 keys per run (`--count` changes this), generated with `secrets`. A key that already exists is replaced by a new one.
2. Cron script: `start [count]` runs the job once, then installs a crontab entry that runs it every minute. `status` shows the entry and recent log lines. `stop` removes it. Other crontab entries are left alone. There is no cleanup job.
3. Key hand-out, in `KeyBuffer`:
   - Claims up to 500 keys at a time in one transaction, marking them as used.
   - Holds the batch in memory and hands out each key once, under a lock.
   - Claims a new batch when 50 or fewer keys are left.
   - After a failed claim, waits 5 seconds before trying again. A claim waits at most 1 second for a connection.
4. `POST /key` returns 200 with `uniqueKey`, or 503 in the error shape when no key is available.

**Verify:**
- `python -m app.jobs.populate_keys`
- `uvicorn app.main:create_app --factory --port 8001`
- `curl -i -X POST localhost:8001/key` returns 200 with a 7 character key.
- `docker compose exec postgres psql -U postgres -d key_service -c 'SELECT used, count(*) FROM keys GROUP BY used'` shows claimed keys as used.
- `./scripts/populate_keys_cron.sh start`, wait two minutes and count again, then `./scripts/populate_keys_cron.sh stop`. On macOS, `/usr/sbin/cron` may need Full Disk Access to run a job in a protected folder such as Desktop.
- `pytest`

**Tests** (concurrency test first):
- **T3.1** Concurrent requests never receive the same key.
- **T3.2** Generated keys are 7 base62 characters.
- **T3.3** A new batch is claimed when the current one runs low.
- **T3.4** An empty pool returns 503.
- **T3.5** `POST /key` returns 200 with a key.
- **T3.17** With the database unavailable, held keys are still served, then 503.
- **T3.19** A population run adds exactly the requested number of new keys, 100 by default.
- **T3.20** The cron script installs, replaces and removes only its own entry, and never overwrites a crontab it cannot read.
- **T3.21** A claim without a database raises `KeyStoreUnavailable`.
- **T3.22** Other errors use the error shape, and an unexpected error does not leak its message.

### `url_generation_service`

**Files touched:** `requirements.txt`, `app/config.py`, `app/clients/key_client.py`, `app/domain/validation.py`, `app/errors.py`, `app/api/errors.py`, `app/api/schemas.py`, `app/api/urls.py`, `app/services/url_service.py`, `app/main.py`, `tests/factories.py`, `tests/unit/test_url_validation.py`, `tests/unit/test_url_service.py`, `tests/unit/test_key_client.py`, `tests/unit/test_config.py`, `tests/conftest.py`, `tests/integration/test_create_url.py`, `tests/integration/test_health.py`

**Changes, in build order:**

1. Key client: calls `POST /key` at `KEY_SERVICE_URL`, with a timeout of `KEY_SERVICE_TIMEOUT_SECONDS` (default 2).
2. Validation (tests first): `http` or `https` only, host required, maximum 2048 characters, no spaces, backslashes or control characters, not the host of `BASE_URL`.
3. Errors: one error shape. Framework validation errors return 400. Unexpected errors return 500.
4. Create endpoint:
   - Reads `X-User-Id` and `longUrl`. Unknown fields are rejected.
   - Gets a key, generates `externalId`, inserts with `IF NOT EXISTS`.
   - `createdAt` is `datetime.now(timezone.utc)` truncated to milliseconds, so the response matches the stored row.
   - Code already exists (the insert is not applied): leave the row unchanged, discard the key and return 503. There is no retry.
   - Any other insert failure, including a timeout: discard the key and return 503.
   - Key service timeout or error: 503.
   - Returns 201 with `userId`, `longUrl`, `shortUrl`, `createdAt`.

**Verify** (with `key_service` running on port 8001 and keys populated):
- `SNOWFLAKE_NODE_ID=1 uvicorn app.main:create_app --factory --port 8000`
- `curl -i -X POST localhost:8000/api/url -H 'X-User-Id: 123' -H 'Content-Type: application/json' -d '{"longUrl":"https://excalidraw.com"}'` returns 201 with a 7 character code.
- Send `"longUrl":"ftp://x.com"`: expect 400.
- Stop `key_service` and repeat the first request: expect 503.
- `pytest`

**Tests:**

Key client
- **T3.18** A 200 response gives the key, and a 503, timeout or malformed body raises a key service error.

Validation
- **T3.6** `http` and `https` pass, and other schemes or a missing host are rejected.
- **T3.7** 2048 characters pass and 2049 fail.
- **T3.8** The service's own domain is rejected in any letter case and with any port.

Create
- **T3.9** A valid request returns 201 with the expected fields and stores the row.
- **T3.10** The same long URL twice gives two different codes.
- **T3.11** An existing code returns 503 without a retry, and the original row is unchanged.
- **T3.13** A database error or timeout returns 503.
- **T3.14** A key service failure returns 503 and stores nothing.
- **T3.15** A bad body, unknown field or bad `X-User-Id` returns 400 in the error shape.
- **T3.16** An unexpected error returns 500 without leaking its message.
- **T3.23** An unknown path or method uses the error shape.
- **T3.24** Key service and base URL settings load, and invalid values fail at startup.

---

## Slice 4: `GET /{shortCode}` with Redis cache

**App:** `url_generation_service`

**Scope:** Redirect with read-aside caching and protection for the database. No click tracking yet.

**Files touched:** `requirements.txt`, `docker-compose.yml`, `app/config.py`, `app/clients/cache.py`, `app/services/redirect_service.py`, `app/api/redirect.py`, `app/api/errors.py`, `app/main.py`, `tests/factories.py`, `tests/unit/test_redirect_service.py`, `tests/integration/test_redirect.py`, `tests/integration/test_redis_cache.py`

**Changes, in build order:**

1. Route that matches only `^/[0-9A-Za-z]{7}$`. Every other unknown path returns 404 in the error shape.
2. Lookup: read Redis, on a miss read Cassandra at `LOCAL_ONE`, then store `externalId` and `longURL` in Redis. Not-found results are not cached.
3. Redis errors and timeouts count as a miss. Redis runs with `allkeys-lfu`.
4. Concurrent misses for one code share one database query.
5. A configured limit on concurrent database lookups per instance. Requests over the limit get 503.
6. Response is 302 with `Location`. Unknown code returns 404, database failure returns 503.

**Verify** (creating the link needs `key_service` running):
- `docker compose up -d redis`
- Create a link, then `curl -i localhost:8000/<code>` returns 302 with `Location`.
- `docker compose exec redis redis-cli GET <code>` shows the cached value.
- `curl -i localhost:8000/zzzzzzz` and `localhost:8000/abc` return 404.
- `docker compose stop redis`: the redirect still returns 302.
- `pytest`

**Tests:**
- **T4.1** A known code returns 302 with the long URL in `Location`.
- **T4.2** An unknown code returns 404 and is not cached.
- **T4.3** Paths of 6 or 8 characters, or with other characters, return 404.
- **T4.4** `/api/health` still reaches the health handler.
- **T4.5** A miss fills the cache, and the next request does not query the database.
- **T4.6** Concurrent misses for one code cause one database query.
- **T4.7** A failed shared query returns 503 to every waiter, and the next request tries again.
- **T4.8** With the cache failing, redirects are served from the database.
- **T4.9** Lookups over the concurrency limit return 503.
- **T4.10** A database failure on a miss returns 503.
- **T4.11** The Redis cache stores and returns `externalId` and `longURL`.

---

## Slice 5: Click tracking

**App:** `url_generation_service`

**Scope:** Publish one event per redirect, and count clicks with a batching worker. This replaces the heartbeat task of the workers from Slice 1. Each worker thread has its own Kafka consumer in one consumer group, so the topic needs at least `NUM_WORKERS` partitions.

**Files touched:** `requirements.txt`, `docker-compose.yml`, `app/config.py`, `app/domain/click_event.py`, `app/clients/event_publisher.py`, `app/services/redirect_service.py`, `app/workers/click_aggregator.py`, `app/workers/click_worker.py`, `app/main.py`, `tests/factories.py`, `tests/unit/test_event_publishing.py`, `tests/unit/test_click_aggregator.py`, `tests/unit/test_click_worker.py`, `tests/integration/test_click_tracking.py`

**Changes, in build order:**

1. Publisher using `confluent-kafka`:
   - No partition key. Message is `{"urlId": ...}`.
   - Bounded in-memory buffer. A full buffer raises at once, so the redirect never waits.
   - Dropped events are counted in an in-process counter and logged.
2. Redirect service publishes after every successful lookup. Publish errors are swallowed.
3. Worker (tests first):
   - Consumes in batches, flushing every 5 seconds or 50,000 messages. Both are configurable.
   - Sums clicks per `urlId` and increments counters with bounded concurrency.
   - Retries failed increments, and commits offsets only after all succeed.
   - Skips and logs malformed messages.
   - Keeps logging the heartbeat every interval, including when there are no messages.
4. Delivery is at-least-once. Counter increments are not idempotent, so a replay or a retry after a timeout can count twice. The design accepts this.

**Verify** (creating the link needs `key_service` running):
- `docker compose up -d kafka`
- `python -m app.workers.click_worker`
- Open a short link 3 times, wait 5 seconds, then `docker compose exec cassandra-1 cqlsh -e 'SELECT * FROM url_shortener.url_clicks'` shows 3.
- Stop Kafka: redirects still return 302.
- `pytest`

**Tests:**

Publishing
- **T5.1** A successful redirect publishes one event with the URL's ID and no key.
- **T5.2** A 404 or 503 publishes nothing.
- **T5.3** A full buffer or publisher error still returns 302 and counts a drop.

Worker
- **T5.4** Repeated clicks in a batch become one increment with the summed delta.
- **T5.5** A batch flushes at the size limit and at the time limit, using an injected `time.monotonic`.
- **T5.6** Offsets are committed only after every increment succeeds.
- **T5.7** A failed increment is retried without repeating the successful ones.
- **T5.8** A crash before commit replays the batch.
- **T5.9** A malformed message is skipped and does not block the batch.
- **T5.11** The worker logs heartbeats while consuming and while idle.

End to end
- **T5.10** Create a link with a stub key client, redirect N times through Kafka and the worker, and read a count of N.

---

## Requirement coverage

| Requirement | Tests |
| --- | --- |
| Create a short link | T3.9, T3.10 |
| 302 redirect | T4.1 |
| Click tracking | T5.1, T5.4, T5.10 |
| No collisions across servers | T2.1, T2.5, T2.9, T3.1, T3.11 |
| Contract between the two apps | T3.5, T3.18 |
| Redirect stays up when Redis or Kafka fails | T4.8, T5.3 |

## Not verified locally

- The throughput targets (100K reads and 1K writes per second). No load test is planned.
- Replication factor 3, replica lag, Redis failover and Postgres standby failover. Local Cassandra runs three nodes with replication factor 2 on one machine.
- No automated test runs the two apps together. The manual steps in Slice 3 cover that.
