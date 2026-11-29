from collections.abc import Sequence

from cassandra import ProtocolVersion
from cassandra.cluster import Cluster, Session


def open_session(hosts: Sequence[str]) -> Session:
    cluster = Cluster(list(hosts), protocol_version=ProtocolVersion.V5)
    try:
        return cluster.connect()
    except Exception:
        cluster.shutdown()
        raise


def close_session(session: Session) -> None:
    # Shutting down the cluster also closes its sessions.
    session.cluster.shutdown()
