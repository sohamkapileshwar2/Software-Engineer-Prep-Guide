from app.config import DEFAULT_POSTGRES_DSN, load_settings


def test_t1_7_settings_load_defaults():
    assert load_settings({}).postgres_dsn == DEFAULT_POSTGRES_DSN


def test_t1_7_settings_load_environment_overrides():
    dsn = "postgresql://someone:secret@db.internal:6000/keys"

    assert load_settings({"POSTGRES_DSN": dsn}).postgres_dsn == dsn
