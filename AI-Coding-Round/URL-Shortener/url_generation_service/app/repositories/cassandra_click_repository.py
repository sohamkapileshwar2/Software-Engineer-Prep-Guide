from cassandra import ConsistencyLevel
from cassandra.cluster import Session
from cassandra.policies import FallthroughRetryPolicy

ADD_CLICKS = "UPDATE url_clicks SET click_count = click_count + ? WHERE url_id = ?"
GET_CLICK_COUNT = "SELECT click_count FROM url_clicks WHERE url_id = ?"


class CassandraClickRepository:
    """Expects a session that is already using the keyspace."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._add = session.prepare(ADD_CLICKS)
        self._add.consistency_level = ConsistencyLevel.LOCAL_QUORUM
        # Counter updates are not idempotent, so only the caller decides to retry.
        self._add.retry_policy = FallthroughRetryPolicy()
        self._get = session.prepare(GET_CLICK_COUNT)
        self._get.consistency_level = ConsistencyLevel.LOCAL_ONE

    def add_clicks(self, url_id: int, delta: int) -> None:
        self._session.execute(self._add, (delta, url_id))

    def get_click_count(self, url_id: int) -> int:
        row = self._session.execute(self._get, (url_id,)).one()
        return row.click_count if row else 0
