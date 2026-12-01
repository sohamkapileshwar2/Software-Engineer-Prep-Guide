from collections.abc import Sequence

from psycopg_pool import ConnectionPool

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

DELETE_USED = "DELETE FROM keys WHERE used = TRUE"


class PostgresKeyRepository:
    """Each method runs in its own transaction, committed when it returns."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def add_keys(self, keys: Sequence[str]) -> int:
        with self._pool.connection() as connection:
            return connection.execute(ADD_KEYS, (list(keys),)).rowcount

    def claim_batch(self, size: int) -> list[str]:
        with self._pool.connection() as connection:
            rows = connection.execute(CLAIM_BATCH, (size,)).fetchall()
        return [unique_key for (unique_key,) in rows]

    def delete_used(self) -> int:
        with self._pool.connection() as connection:
            return connection.execute(DELETE_USED).rowcount
