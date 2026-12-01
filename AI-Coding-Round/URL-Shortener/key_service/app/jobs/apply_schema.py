"""Create the tables: `python -m app.jobs.apply_schema`. Safe to run twice."""

from pathlib import Path

import psycopg

from app.config import load_settings

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "db" / "schema.sql"


def apply_schema(dsn: str) -> None:
    with psycopg.connect(dsn) as connection:
        connection.execute(SCHEMA_PATH.read_text())


def main() -> None:
    apply_schema(load_settings().postgres_dsn)
    print("Schema applied")


if __name__ == "__main__":
    main()
