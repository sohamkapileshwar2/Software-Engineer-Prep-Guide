"""Add new random keys to the pool: `python -m app.jobs.populate_keys --count 100`."""

import argparse
import logging
from collections.abc import Callable, Sequence

from app.config import load_settings
from app.domain.key import generate_key
from app.repositories.interfaces import KeyRepository
from app.repositories.postgres_key_repository import PostgresKeyRepository
from app.repositories.postgres_pool import open_pool

DEFAULT_KEY_COUNT = 100

logger = logging.getLogger("populate_keys")


def populate_keys(
    repository: KeyRepository, count: int, generate: Callable[[], str] = generate_key
) -> int:
    """Add exactly `count` new keys. A key that already exists is replaced."""
    added = 0
    while added < count:
        added += repository.add_keys([generate() for _ in range(count - added)])
    return added


def parse_arguments(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Add new keys to the key pool.")
    parser.add_argument("--count", type=_positive_integer, default=DEFAULT_KEY_COUNT)
    return parser.parse_args(arguments)


def _positive_integer(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def main() -> None:
    arguments = parse_arguments()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with open_pool(load_settings().postgres_dsn) as pool:
        added = populate_keys(PostgresKeyRepository(pool), arguments.count)
    logger.info("Added %d keys", added)


if __name__ == "__main__":
    main()
