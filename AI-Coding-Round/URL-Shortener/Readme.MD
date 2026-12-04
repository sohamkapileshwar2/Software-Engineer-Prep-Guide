[Playbook · Build]

Prompt: Build a URL shortener: a form takes a long URL and returns a short link, /abc123 redirects to the original, and we track clicks per link.

Expected: a create API and a redirect route (301 or 302, and why), base62 or hash codes with collision handling, a database table, a click counter, a minimal web page.

Probes: a read:write ratio of 100:1 (caching the redirect), custom aliases, expiry, how to generate IDs across many servers, why updating a counter on every click is slow and how to batch it.

---

# How to run

Needs Docker and Python 3.12. Run every command from the `URL-Shortener` folder, each numbered step in its own terminal where it says so.

## One-time setup

**1. Start the databases and Kafka (Docker)**
```bash
(cd key_service && docker compose up -d --wait)                # Postgres
(cd url_generation_service && docker compose up -d --wait)     # Cassandra (3 nodes), Redis, Kafka
```
Cassandra takes a couple of minutes to be healthy.

**2. Install dependencies**
```bash
for d in key_service url_generation_service; do
  (cd $d && python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt)
done
```

**3. Create the tables**
```bash
(cd key_service && .venv/bin/python -m app.jobs.apply_schema)
(cd url_generation_service && .venv/bin/python -m app.jobs.apply_schema)
```

## Start the app (four terminals)

**4. Key service** (port 8001)
```bash
cd key_service && .venv/bin/uvicorn app.main:create_app --factory --port 8001
```

**5. Key population cron job.** Adds 100 keys now, then every minute. Run it before step 6, because the URL service needs keys.
```bash
cd key_service && ./scripts/populate_keys_cron.sh start
```
Check it with `./scripts/populate_keys_cron.sh status` and stop it with `./scripts/populate_keys_cron.sh stop`. On macOS, cron may need Full Disk Access if the project is in a protected folder such as Desktop.

**6. URL service** (port 8000)
```bash
cd url_generation_service && SNOWFLAKE_NODE_ID=1 .venv/bin/uvicorn app.main:create_app --factory --port 8000
```

**7. Click workers.** Count clicks from Kafka into Cassandra (2 workers by default, change with `NUM_WORKERS`).
```bash
cd url_generation_service && KAFKA_BOOTSTRAP_SERVERS=127.0.0.1:9092 .venv/bin/python -m app.workers.click_worker
```

## Use it

- Open **http://localhost:8000**. Paste a long URL, click **Shorten**, and your new link appears in the list.
- Open a short link such as `http://localhost:8000/abc1234` to be redirected. Clicks are counted about 5 seconds later.

## Run the tests

With everything in step 1 running:
```bash
(cd key_service && .venv/bin/python -m pytest)
(cd url_generation_service && .venv/bin/python -m pytest)
```

## Stop everything

Press Ctrl+C in each terminal, run `./scripts/populate_keys_cron.sh stop` in `key_service`, then `docker compose down` in both service folders.
