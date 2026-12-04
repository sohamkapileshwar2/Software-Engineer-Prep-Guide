import pytest

from app.config import (
    ConfigError,
    load_api_settings,
    load_cassandra_settings,
    load_worker_settings,
)
from app.main import create_app


def test_t1_2_api_settings_load_defaults():
    settings = load_api_settings({"SNOWFLAKE_NODE_ID": "7"})

    assert settings.base_url == "http://localhost:8000"
    assert settings.cassandra_hosts == ("127.0.0.1",)
    assert settings.cassandra_keyspace == "url_shortener"
    assert settings.cassandra_replication_factor == 2
    assert settings.snowflake_node_id == 7


def test_t1_2_api_settings_load_environment_overrides():
    settings = load_api_settings(
        {
            "BASE_URL": "https://sho.rt",
            "CASSANDRA_HOSTS": "10.0.0.1, 10.0.0.2",
            "CASSANDRA_KEYSPACE": "other",
            "CASSANDRA_REPLICATION_FACTOR": "3",
            "SNOWFLAKE_NODE_ID": "12",
        }
    )

    assert settings.base_url == "https://sho.rt"
    assert settings.cassandra_hosts == ("10.0.0.1", "10.0.0.2")
    assert settings.cassandra_keyspace == "other"
    assert settings.cassandra_replication_factor == 3
    assert settings.snowflake_node_id == 12


def test_t1_2_worker_settings_load_defaults_and_overrides():
    assert load_worker_settings({}).heartbeat_seconds == 5
    assert load_worker_settings({"WORKER_HEARTBEAT_SECONDS": "0.5"}).heartbeat_seconds == 0.5


@pytest.mark.parametrize("node_id", ["0", "1023"])
def test_t1_3_node_id_limits_are_accepted(node_id):
    assert load_api_settings({"SNOWFLAKE_NODE_ID": node_id}).snowflake_node_id == int(node_id)


@pytest.mark.parametrize("env", [{}, *({"SNOWFLAKE_NODE_ID": v} for v in ["", "-1", "1024", "abc", "1.5"])])
def test_t1_3_missing_or_invalid_node_id_is_rejected(env):
    with pytest.raises(ConfigError, match="SNOWFLAKE_NODE_ID"):
        load_api_settings(env)


def test_t1_3_app_fails_at_startup_without_node_id(monkeypatch):
    monkeypatch.delenv("SNOWFLAKE_NODE_ID", raising=False)

    with pytest.raises(ConfigError, match="SNOWFLAKE_NODE_ID"):
        create_app()


@pytest.mark.parametrize("interval", ["0", "-1", "", "abc", "nan", "inf"])
def test_t1_10_invalid_heartbeat_interval_is_rejected(interval):
    with pytest.raises(ConfigError, match="WORKER_HEARTBEAT_SECONDS"):
        load_worker_settings({"WORKER_HEARTBEAT_SECONDS": interval})


def test_t1_11_num_workers_defaults_to_two_and_accepts_overrides():
    assert load_worker_settings({}).num_workers == 2
    assert load_worker_settings({"NUM_WORKERS": "4"}).num_workers == 4


@pytest.mark.parametrize("num_workers", ["0", "-1", "", "abc", "1.5"])
def test_t1_11_invalid_num_workers_is_rejected(num_workers):
    with pytest.raises(ConfigError, match="NUM_WORKERS"):
        load_worker_settings({"NUM_WORKERS": num_workers})


def test_t2_14_cassandra_settings_load_without_node_id():
    settings = load_cassandra_settings({"CASSANDRA_KEYSPACE": "other_1"})

    assert settings.cassandra_hosts == ("127.0.0.1",)
    assert settings.cassandra_keyspace == "other_1"
    assert settings.cassandra_replication_factor == 2


@pytest.mark.parametrize("keyspace", ["", "1abc", "a-b", "a b", "a;DROP", "a" * 49])
def test_t2_14_invalid_keyspace_name_is_rejected(keyspace):
    with pytest.raises(ConfigError, match="CASSANDRA_KEYSPACE"):
        load_cassandra_settings({"CASSANDRA_KEYSPACE": keyspace})


def test_t3_24_key_service_settings_load_defaults_and_overrides():
    defaults = load_api_settings({"SNOWFLAKE_NODE_ID": "1"})
    overrides = load_api_settings(
        {
            "SNOWFLAKE_NODE_ID": "1",
            "KEY_SERVICE_URL": "http://keys:9000",
            "KEY_SERVICE_TIMEOUT_SECONDS": "0.5",
            "BASE_URL": "https://sho.rt/",
        }
    )

    assert defaults.key_service_url == "http://localhost:8001"
    assert defaults.key_service_timeout_seconds == 2
    assert overrides.key_service_url == "http://keys:9000"
    assert overrides.key_service_timeout_seconds == 0.5
    assert overrides.base_url == "https://sho.rt"


@pytest.mark.parametrize("name", ["BASE_URL", "KEY_SERVICE_URL"])
@pytest.mark.parametrize("value", ["", "localhost:8000", "ftp://host", "http://", "http://[bad"])
def test_t3_24_invalid_service_urls_are_rejected(name, value):
    with pytest.raises(ConfigError, match=name):
        load_api_settings({"SNOWFLAKE_NODE_ID": "1", name: value})


@pytest.mark.parametrize("timeout", ["0", "-1", "abc", "nan", "inf"])
def test_t3_24_an_invalid_key_service_timeout_is_rejected(timeout):
    with pytest.raises(ConfigError, match="KEY_SERVICE_TIMEOUT_SECONDS"):
        load_api_settings({"SNOWFLAKE_NODE_ID": "1", "KEY_SERVICE_TIMEOUT_SECONDS": timeout})


def test_t4_settings_load_defaults_and_overrides():
    defaults = load_api_settings({"SNOWFLAKE_NODE_ID": "1"})
    assert defaults.redis_url == "redis://localhost:6379/0"
    assert defaults.redis_timeout_seconds == 0.2
    assert defaults.cache_ttl_seconds == 300
    assert defaults.max_concurrent_db_lookups == 50

    custom = load_api_settings(
        {
            "SNOWFLAKE_NODE_ID": "1",
            "REDIS_URL": "redis://cache:6380/1",
            "REDIS_TIMEOUT_SECONDS": "0.5",
            "REDIS_CACHE_TTL_SECONDS": "60",
            "MAX_CONCURRENT_DB_LOOKUPS": "8",
        }
    )
    assert custom.redis_url == "redis://cache:6380/1"
    assert custom.redis_timeout_seconds == 0.5
    assert custom.cache_ttl_seconds == 60
    assert custom.max_concurrent_db_lookups == 8


@pytest.mark.parametrize(
    "name, value",
    [
        ("REDIS_URL", "http://cache"),
        ("REDIS_URL", "redis://"),
        ("REDIS_TIMEOUT_SECONDS", "0"),
        ("REDIS_CACHE_TTL_SECONDS", "0"),
        ("REDIS_CACHE_TTL_SECONDS", "soon"),
        ("MAX_CONCURRENT_DB_LOOKUPS", "0"),
        ("MAX_CONCURRENT_DB_LOOKUPS", "many"),
    ],
)
def test_t4_invalid_settings_are_rejected(name, value):
    with pytest.raises(ConfigError, match=name):
        load_api_settings({"SNOWFLAKE_NODE_ID": "1", name: value})


def test_t5_settings_load_defaults_and_overrides():
    api = load_api_settings({"SNOWFLAKE_NODE_ID": "1"})
    assert api.kafka_bootstrap_servers == "localhost:9092"
    assert api.click_topic == "click-events"
    assert api.publisher_buffer_messages == 100_000

    worker = load_worker_settings({})
    assert worker.kafka_bootstrap_servers == "localhost:9092"
    assert worker.click_topic == "click-events"
    assert worker.consumer_group == "click-workers"
    assert worker.batch_max_messages == 50_000
    assert worker.batch_flush_seconds == 5

    custom = load_worker_settings(
        {
            "KAFKA_BOOTSTRAP_SERVERS": "k1:9092,k2:9092",
            "CLICK_TOPIC": "clicks.v2",
            "CLICK_CONSUMER_GROUP": "g",
            "BATCH_MAX_MESSAGES": "10",
            "BATCH_FLUSH_SECONDS": "0.5",
        }
    )
    assert (custom.kafka_bootstrap_servers, custom.click_topic, custom.consumer_group) == ("k1:9092,k2:9092", "clicks.v2", "g")
    assert (custom.batch_max_messages, custom.batch_flush_seconds) == (10, 0.5)


@pytest.mark.parametrize(
    "name, value",
    [
        ("KAFKA_BOOTSTRAP_SERVERS", " "),
        ("CLICK_TOPIC", "bad topic"),
        ("CLICK_TOPIC", ""),
        ("BATCH_MAX_MESSAGES", "0"),
        ("BATCH_FLUSH_SECONDS", "0"),
    ],
)
def test_t5_invalid_worker_settings_are_rejected(name, value):
    with pytest.raises(ConfigError, match=name):
        load_worker_settings({name: value})


def test_t5_invalid_publisher_buffer_is_rejected():
    with pytest.raises(ConfigError, match="KAFKA_BUFFER_MAX_MESSAGES"):
        load_api_settings({"SNOWFLAKE_NODE_ID": "1", "KAFKA_BUFFER_MAX_MESSAGES": "0"})
