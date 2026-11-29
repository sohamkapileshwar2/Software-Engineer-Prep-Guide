from app.repositories.postgres_pool import open_pool


def test_t1_6_pool_connects_and_runs_a_query(settings):
    pool = open_pool(settings.postgres_dsn)
    try:
        with pool.connection() as connection:
            row = connection.execute("SELECT 1").fetchone()
    finally:
        pool.close()

    assert row == (1,)
