import random

import pytest

from app.repositories.cassandra_click_repository import CassandraClickRepository


@pytest.fixture
def repository(cassandra_session) -> CassandraClickRepository:
    return CassandraClickRepository(cassandra_session)


def new_url_id() -> int:
    return random.randrange(1, 2**63)


def test_t2_8_two_deltas_for_one_url_add_up(repository):
    url_id, other_url_id = new_url_id(), new_url_id()

    repository.add_clicks(url_id, 3)
    repository.add_clicks(url_id, 4)
    repository.add_clicks(other_url_id, 1)

    assert repository.get_click_count(url_id) == 7
    assert repository.get_click_count(other_url_id) == 1


def test_t2_8_unknown_url_reads_zero(repository):
    assert repository.get_click_count(new_url_id()) == 0
