from datetime import timezone

from cassandra import ConsistencyLevel, OperationTimedOut, WriteFailure, WriteTimeout
from cassandra.cluster import Session
from cassandra.connection import ConnectionException
from cassandra.policies import FallthroughRetryPolicy
from cassandra.protocol import ErrorMessage

from app.domain.url import Url
from app.errors import WriteOutcomeUnknown

# Server error "CAS write unknown". The driver has no exception class for it.
CAS_WRITE_UNKNOWN_CODE = 0x1700

INSERT_IF_ABSENT = """
INSERT INTO urls_by_code (short_code, external_id, created_by, created_at, long_url)
VALUES (?, ?, ?, ?, ?)
IF NOT EXISTS
"""

FIND_BY_CODE = """
SELECT short_code, external_id, created_by, created_at, long_url
FROM urls_by_code
WHERE short_code = ?
"""


# A scan of every partition. Fine for a small table, such as the one behind the UI.
LIST_URLS = """
SELECT short_code, external_id, created_by, created_at, long_url
FROM urls_by_code
LIMIT ?
"""


class CassandraUrlRepository:
    """Expects a session that is already using the keyspace."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._insert = session.prepare(INSERT_IF_ABSENT)
        self._insert.consistency_level = ConsistencyLevel.LOCAL_QUORUM
        self._insert.serial_consistency_level = ConsistencyLevel.LOCAL_SERIAL
        # A retried insert would report "not applied" if the first try had worked.
        self._insert.retry_policy = FallthroughRetryPolicy()
        self._find = session.prepare(FIND_BY_CODE)
        self._find.consistency_level = ConsistencyLevel.LOCAL_ONE
        self._list = session.prepare(LIST_URLS)
        self._list.consistency_level = ConsistencyLevel.LOCAL_ONE

    def insert_if_absent(self, url: Url) -> bool:
        values = (url.short_code, url.external_id, url.created_by, url.created_at, url.long_url)
        try:
            result = self._session.execute(self._insert, values)
        except (WriteTimeout, WriteFailure, OperationTimedOut, ConnectionException) as error:
            raise WriteOutcomeUnknown(url.short_code) from error
        except ErrorMessage as error:
            if error.code != CAS_WRITE_UNKNOWN_CODE:
                raise
            raise WriteOutcomeUnknown(url.short_code) from error
        return result.was_applied

    def find_by_code(self, short_code: str) -> Url | None:
        row = self._session.execute(self._find, (short_code,)).one()
        if row is None:
            return None
        return _to_url(row)

    def list_urls(self, limit: int) -> list[Url]:
        return [_to_url(row) for row in self._session.execute(self._list, (limit,))]


def _to_url(row) -> Url:
    return Url(
        short_code=row.short_code,
        external_id=row.external_id,
        created_by=row.created_by,
        # The driver returns UTC times without a timezone.
        created_at=row.created_at.replace(tzinfo=timezone.utc),
        long_url=row.long_url,
    )
