from collections.abc import Sequence

import psycopg
from psycopg_pool import ConnectionPool

from app.errors import KeyStoreUnavailable

# Requests wait on a claim, so give up on a connection well before callers do.
CLAIM_CONNECTION_TIMEOUT_SECONDS = 1.0

ADD_KEYS = """
INSERT INTO keys (unique_key)
SELECT unnest(%s::text[])
ON CONFLICT (unique_key) DO NOTHING
"""

# SKIP LOCKED lets concurrent claims pick different rows without waiting.
# MATERIALIZED makes the rows be picked once, so LIMIT holds under any query plan.
CLAIM_BATCH = """
WITH picked AS MATERIALIZED (
    SELECT unique_key
    FROM keys
    WHERE used = FALSE
    LIMIT %s
    FOR UPDATE SKIP LOCKED
)
UPDATE keys
SET used = TRUE
FROM picked
WHERE keys.unique_key = picked.unique_key
RETURNING keys.unique_key
"""


class PostgresKeyRepository:
    """Each method runs in its own transaction, committed when it returns."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def add_keys(self, keys: Sequence[str]) -> int:
        with self._pool.connection() as connection:
            return connection.execute(ADD_KEYS, (list(keys),)).rowcount

    def claim_batch(self, size: int) -> list[str]:
        try:
            with self._pool.connection(timeout=CLAIM_CONNECTION_TIMEOUT_SECONDS) as connection:
                rows = connection.execute(CLAIM_BATCH, (size,)).fetchall()
        # Covers lost connections, and the pool timing out or being closed.
        except psycopg.OperationalError as error:
            raise KeyStoreUnavailable from error
        return [unique_key for (unique_key,) in rows]
