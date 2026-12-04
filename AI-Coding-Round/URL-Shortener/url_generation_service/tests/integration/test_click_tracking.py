import threading
import time
import uuid
from dataclasses import replace

import pytest
from confluent_kafka.admin import AdminClient, NewTopic
from fastapi.testclient import TestClient

from app.config import load_worker_settings
from app.main import create_app
from app.repositories.cassandra_click_repository import CassandraClickRepository
from app.repositories.cassandra_url_repository import CassandraUrlRepository
from app.workers.click_worker import run_worker
from tests.factories import StubCache, StubKeyClient

LONG_URL = "https://excalidraw.com"


@pytest.fixture
def topic(api_settings):
    """A topic of its own, so runs do not see each other's events."""
    name = f"click-events-test-{uuid.uuid4().hex[:8]}"
    admin = AdminClient({"bootstrap.servers": api_settings.kafka_bootstrap_servers})
    admin.create_topics([NewTopic(name, num_partitions=2, replication_factor=1)])[name].result(30)
    yield name
    admin.delete_topics([name])[name].result(30)


def test_t5_10_redirects_through_kafka_and_the_worker_become_a_click_count(
    app_settings, cassandra_session, topic
):
    settings = replace(app_settings, click_topic=topic)
    worker_settings = replace(
        load_worker_settings({"WORKER_HEARTBEAT_SECONDS": "60"}),
        click_topic=topic,
        consumer_group=f"test-{topic}",
        batch_flush_seconds=0.5,
        num_workers=1,
    )
    clicks = CassandraClickRepository(cassandra_session)
    stop = threading.Event()
    worker = threading.Thread(target=run_worker, args=(worker_settings, clicks, stop))
    worker.start()
    code = uuid.uuid4().hex[:7]
    try:
        app = create_app(settings, key_client=StubKeyClient([code]), cache=StubCache())
        with TestClient(app, follow_redirects=False) as client:
            created = client.post("/api/url", json={"longUrl": LONG_URL}, headers={"X-User-Id": "1"})
            assert created.status_code == 201
            for _ in range(5):
                assert client.get(f"/{code}").status_code == 302

        url_id = CassandraUrlRepository(cassandra_session).find_by_code(code).external_id
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and clicks.get_click_count(url_id) < 5:
            time.sleep(0.25)
        assert clicks.get_click_count(url_id) == 5
    finally:
        stop.set()
        worker.join(15)
