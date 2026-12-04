# About the service

URL shortener app that gives user ability to get short URLs (suffixes) for any long URLs. Also includes tracking clicks

# Functional Requirements

- User can use create API and send a long URL and get a short URL in return
- Navigating to the short URL should redirect to the long URL. 302 redirect, so repeat clicks keep reaching the server and get counted
- Track clicks for each of the short URL
- Extensible cutom alias/url capability
- Extensible expiry for each short URL

# Non-Functional Requirement

- 100:1 Read write ratio. 100K RPS, 1k WPS
- Scale to 10 M users
- Generating unique URLs across distributed servers. No collision.

# Capacity Estimation

Assumptions: 1K writes per second is sustained, one URL takes about 500 bytes (URL row, usage row and indexes), one click event takes about 100 bytes.

| What | Estimate |
|---|---|
| New URLs | 86.4M per day, about 31.5B per year |
| Database storage | About 16 TB per year, about 79 TB in 5 years |
| Redirects | 100K per second, about 8.6B per day |
| Database reads at 90% cache hit ratio | About 10K per second |
| Kafka throughput | About 10 MB per second, about 864 GB per day before replication |
| Cache memory | 20M hot URLs x 600 bytes, about 12 GB (assumed hot set) |
| Key space | 62^7 is about 3.5 trillion keys, about 111 years at 1K writes per second |

# Entities

1. User (userID, email, first_name, last_name) - We dont store this. We just keep user ID

2. URL
- externalId BIGINT (PK, snowflake ID)
- createdBy (userID)
- createdAt timestamp
- longURL str
- shortCode str (UNIQUE. Only the 7 character code is stored, not the full short URL)

3. Usage
- urlID BIGINT (PK, FK to URL.externalId)
- clickCount BIGINT

A usage row is created by the first upsert for that URL. No row means zero clicks.

4. Key (stored in the Key DB)
- uniqueKey str (PK, 7 base62 characters)
- used bool

## Identifiers

- `shortCode` is the public identifier. Redirects look up by it.
- `externalId` is the internal primary key. It is a compact 8 byte number, used as the foreign key in Usage and carried in click events.

The URL service generates the snowflake ID in process: 41 bits of timestamp, 10 bits of worker ID and 12 bits of sequence.

- Each URL service instance gets a unique worker ID at startup.
- If the clock moves backwards, the instance waits until it catches up before issuing IDs.

# APIs

Management APIs live under `/api`. Short links live at the root.

The API Gateway authenticates the caller and sends the user ID in the `X-User-Id` header. It removes any `X-User-Id` sent by the client, and the services are reachable only through the gateway.

A header is better than a body field because:
- The body holds only data the client controls, and identity stays separate from it.
- The gateway can set a header without parsing or rewriting the body.
- It works the same way for every method, including GET requests that have no body.

1. POST /api/url

```python
Request
Headers: X-User-Id: 123
{
    longUrl: "https://excalidraw.com"
}
```

```python
Response 201
{
    userId: 123,
    longUrl: "https://excalidraw.com",
    shortUrl: "https://localhost:8000/A882HA2",
    createdAt: "2026-10-09 12:12:22+00:00"
}
```

Validation on `longUrl`:
- Only `http` and `https` schemes
- Maximum length of 2048 characters
- Cannot point to the service's own domain, which prevents redirect loops

The same long URL can have multiple short links.

| Status | When |
|---|---|
| 400 | Invalid body or `longUrl` |
| 503 | Key generation service or database unavailable |

2. GET /{shortCode}

```python
Request
{}
```

```python
Response 302 (Sending 302 tells browser to not cache the URL)

Location "https://excalidraw.com"
{}
```

| Status | When |
|---|---|
| 404 | Unknown short code |
| 503 | Cache miss and the database is unavailable or over its fallback limit |

## Routing

The gateway and the service route by path shape:

- `/api/...` goes to the management API handlers.
- A single segment of exactly 7 base62 characters (`^/[0-9A-Za-z]{7}$`) goes to the redirect handler.
- Anything else returns 404.

A future API such as `GET /api/url` can never be read as a short code. Without the prefix, a 7 character route such as `/metrics` would collide with a possible short code.

## Error format

All errors use one shape.

```python
{
    error: {
        code: "INVALID_URL",
        message: "longUrl must use http or https"
    }
}
```

## Key generation service API

POST /key. It is a POST because claiming a key changes state.

```python
Response 200
{
    uniqueKey: "A882HA2"
}
```

Returns 503 when no key is available.

# High Level Design

![URL Shortener HLD](./static/URL-Shortener-HLD.png)

# Database

## Choice

Postgres for both the URL data and the keys.

- A UNIQUE constraint guarantees that a short code is never assigned twice.
- Click counts are updated with an atomic upsert.
- Transactions and `FOR UPDATE SKIP LOCKED` make concurrent key claims simple and safe.
- A foreign key links Usage to URL.

Trade-off: the main access pattern is a key lookup, so a key-value store such as DynamoDB or Cassandra would also fit and shards automatically. With Postgres, we have to build and operate sharding ourselves.

## Sharding

A single Postgres table is limited to 32 TB with the default page size. Backups, restores, vacuum and index rebuilds become painful well before that, so we plan for about 4 TB per instance.

| Horizon | Data | Shards needed |
|---|---|---|
| Year 1 | About 16 TB | 4 |
| Year 5 | About 79 TB | 20 |

Storage drives the shard count. At year 1 each shard handles only about 250 writes and 2.5K reads per second.

- Shard key is `shortCode`, so a redirect reads exactly one shard.
- A stable hash of `shortCode` maps to one of 256 logical shards, and logical shards map to Postgres instances. Adding instances moves logical shards without rehashing.
- A usage row lives on the same shard as its URL, so the foreign key still works.
- The UNIQUE constraint on `shortCode` holds globally, because the same code always maps to the same shard.

## Replication

- Each URL shard has a primary and a read replica. Writes go to the primary and redirect lookups go to the replica. A replica is promoted if the primary fails.
- A new short link can return 404 for a few seconds because of replication lag. This is acceptable.
- The Key DB has a primary and a standby replica.
- Replication is asynchronous, so a primary failure can lose the last few seconds of writes.

# Key Generation

- The CRON job runs every minute and adds random keys (100 by default), generated with a cryptographically secure random source, so codes are hard to guess.
- It inserts them with `ON CONFLICT DO NOTHING`, so duplicates are skipped.
- The key generation service claims 500 keys at a time and holds them in memory. It claims a new batch when the current one runs low.
- The URL service makes one call per key. The service hands out each key from the batch only once.
- Multiple key generation service instances can run. Each claims its own batch.
- Keys held in memory are lost if an instance crashes. This is acceptable given the size of the key space.

Claim a batch:

```sql
UPDATE keys
SET used = TRUE
WHERE unique_key IN (
    SELECT unique_key
    FROM keys
    WHERE used = FALSE
    LIMIT 500
    FOR UPDATE SKIP LOCKED
)
RETURNING unique_key;
```

A partial index keeps the query fast:

```sql
CREATE INDEX idx_keys_unused ON keys (unique_key) WHERE used = FALSE;
```

Used rows are kept, so a key that was handed out is never generated again. The table grows with the number of links.

# Caching

- Redis, read-aside, LFU eviction.
- Key is `shortCode`. Value is `externalId` and `longURL`.
- Target hit ratio is 90%, which leaves about 10K reads per second for Postgres.
- Redis runs as a primary with a replica and automatic failover. Sharding is not needed for now.
- Concurrent misses for the same code are combined into one database query.
- Each URL service instance limits concurrent database lookups, so a Redis outage cannot overload Postgres. Requests over the limit get 503.

# Click Tracking

1. On every successful redirect, the URL service publishes an event to Kafka.

```python
{
    urlId: 7234881920012345,
    shortCode: "A882HA2"    # used to pick the database shard
}
```

2. Events have no partition key, so a popular link is spread across partitions. Counting does not need ordering.
3. Workers consume messages in batches, flushing every 5 seconds or 50,000 messages (starting values).
4. Each worker sums the clicks per `urlId` and groups the rows by shard.
5. Rows are sorted by `urlId`, because workers can update the same rows and a consistent order avoids deadlocks. The worker runs one upsert per shard:

```sql
INSERT INTO usage (url_id, click_count)
VALUES (:url_id_1, :delta_1), (:url_id_2, :delta_2)
ON CONFLICT (url_id)
DO UPDATE SET click_count = usage.click_count + EXCLUDED.click_count;
```

6. Offsets are committed only after all upserts succeed.

## Delivery guarantee

Workers use at-least-once delivery. A crash before the offset commit replays the batch, so some clicks can be counted twice. This is acceptable.

## Producer behaviour

- Publishing is asynchronous. A redirect never waits for Kafka and never fails because of it.
- The Kafka client library keeps events in a bounded in-memory buffer. When the buffer is full, events are dropped and counted in a metric.
- The client must be configured not to block when the buffer is full. For example, the Java producer blocks for up to `max.block.ms` by default.
- Losing some click events is acceptable.

# Flows

## Create

1. The client calls `POST /api/url`. The API Gateway authenticates it and sets `X-User-Id`.
2. The URL service validates `longUrl`.
3. It gets a key from the key generation service.
4. It generates the `externalId`.
5. It inserts the URL into the primary of the shard for that code.
6. It returns 201 with the short URL.

## Redirect

1. The client calls `GET /{shortCode}`.
2. The URL service looks up the code in Redis.
3. On a miss, it reads the shard's read replica and stores the result in Redis.
4. If the code does not exist, it returns 404.
5. It publishes the click event without waiting.
6. It returns 302 with the long URL in `Location`.

## Failures

| Failure | Behaviour |
|---|---|
| Key generation service down | Create returns 503. Redirects are not affected |
| Insert fails after a key is claimed | The key is discarded and create returns 503 |
| Insert rejected because the code already exists | The existing row is left unchanged, the key is discarded and create returns 503. This happens only if the key service hands out a stored code, for example after its database is restored |
| Redis down | Lookups go to Postgres up to the fallback limit, then return 503 |
| Kafka down | Redirects work. Events are buffered, then dropped when the buffer is full |
| Shard primary down | Creates for that shard return 503 until a replica is promoted. Redirects continue from a replica |
| Worker crashes | Its batch is processed again by another worker |

# Add-on Features

- Idempotency key on `POST /api/url`, so a retried request returns the same short link. Until then a retry creates a new link.
