from collections.abc import Sequence

from cassandra import ProtocolVersion
from cassandra.cluster import EXEC_PROFILE_DEFAULT, Cluster, ExecutionProfile, Session
from cassandra.policies import DCAwareRoundRobinPolicy, TokenAwarePolicy

# The datacenter name of a default Cassandra node. LOCAL_* consistency levels
# and the keyspace replication refer to it.
LOCAL_DATACENTER = "datacenter1"


def open_session(hosts: Sequence[str]) -> Session:
    profile = ExecutionProfile(
        load_balancing_policy=TokenAwarePolicy(DCAwareRoundRobinPolicy(local_dc=LOCAL_DATACENTER))
    )
    cluster = Cluster(
        list(hosts),
        protocol_version=ProtocolVersion.V5,
        execution_profiles={EXEC_PROFILE_DEFAULT: profile},
    )
    try:
        return cluster.connect()
    except Exception:
        cluster.shutdown()
        raise


def close_session(session: Session) -> None:
    # Shutting down the cluster also closes its sessions.
    session.cluster.shutdown()
