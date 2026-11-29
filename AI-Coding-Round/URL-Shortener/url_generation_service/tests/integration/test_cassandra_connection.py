from app.repositories.cassandra_session import close_session, open_session


def test_t1_4_session_connects_and_runs_a_query(api_settings):
    session = open_session(api_settings.cassandra_hosts)
    try:
        row = session.execute("SELECT release_version FROM system.local").one()
    finally:
        close_session(session)

    assert row.release_version


def test_t1_15_driver_sees_three_nodes_and_queries_each(api_settings):
    session = open_session(api_settings.cassandra_hosts)
    try:
        hosts = session.cluster.metadata.all_hosts()
        # `host=` sends the query to that node, and fails if it cannot be reached.
        answered_by = {
            session.execute("SELECT host_id FROM system.local", host=host).one().host_id
            for host in hosts
        }
    finally:
        close_session(session)

    assert len(hosts) == 3
    assert answered_by == {host.host_id for host in hosts}
