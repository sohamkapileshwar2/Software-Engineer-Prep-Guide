from concurrent.futures import ThreadPoolExecutor

from app.id_generator import SnowflakeIdGenerator


def test_concurrent_generation_yields_unique_digit_strings() -> None:
    """T2.1"""
    generator = SnowflakeIdGenerator(worker_id=0)
    # More than the 4096 IDs available per millisecond, shared across threads.
    total = 20_000

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: generator.new_id(), range(total)))

    assert len(set(ids)) == total
    assert all(isinstance(new_id, str) and new_id.isdigit() for new_id in ids)
