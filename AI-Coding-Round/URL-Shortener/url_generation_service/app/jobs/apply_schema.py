"""Create the keyspace and tables: `python -m app.jobs.apply_schema`. Safe to run twice."""

from pathlib import Path

from cassandra.cluster import Session

from app.config import load_cassandra_settings
from app.repositories.cassandra_session import LOCAL_DATACENTER, close_session, open_session

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "db" / "schema.cql"


def apply_schema(session: Session, keyspace: str, replication_factor: int) -> None:
    """Create what is missing, and leave the session using the keyspace.

    An existing keyspace keeps its replication factor.
    """
    session.execute(
        f"CREATE KEYSPACE IF NOT EXISTS {keyspace} WITH replication = "
        f"{{'class': 'NetworkTopologyStrategy', '{LOCAL_DATACENTER}': {replication_factor}}}"
    )
    session.set_keyspace(keyspace)
    # The driver runs one statement at a time.
    for statement in SCHEMA_PATH.read_text().split(";"):
        if statement.strip():
            session.execute(statement)


def main() -> None:
    settings = load_cassandra_settings()
    session = open_session(settings.cassandra_hosts)
    try:
        apply_schema(session, settings.cassandra_keyspace, settings.cassandra_replication_factor)
    finally:
        close_session(session)
    print("Schema applied")


if __name__ == "__main__":
    main()
