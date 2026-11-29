from psycopg_pool import ConnectionPool

CONNECT_TIMEOUT_SECONDS = 10


def open_pool(dsn: str) -> ConnectionPool:
    """Open a pool and wait until it is connected, so a bad setup fails early."""
    pool = ConnectionPool(dsn, open=False)
    try:
        pool.open(wait=True, timeout=CONNECT_TIMEOUT_SECONDS)
    except Exception:
        pool.close()
        raise
    return pool
