import re

import pytest

from app.domain.key import generate_key
from app.jobs.populate_keys import DEFAULT_KEY_COUNT, parse_arguments, populate_keys
from tests.factories import StubKeyRepository


def test_t3_2_generated_keys_are_7_base62_characters():
    keys = [generate_key() for _ in range(2000)]

    assert all(re.fullmatch(r"[0-9A-Za-z]{7}", key) for key in keys)
    # All three character groups appear, so the whole alphabet is in use.
    characters = "".join(keys)
    assert any(c.isdigit() for c in characters)
    assert any(c.isupper() for c in characters)
    assert any(c.islower() for c in characters)


def test_t3_19_one_run_adds_exactly_the_requested_number_of_keys():
    repository = StubKeyRepository()
    repository.stored = {"aaaaaaa"}
    generated = iter(["aaaaaaa", "bbbbbbb", "bbbbbbb", "ccccccc", "ddddddd"])

    added = populate_keys(repository, 3, generate=lambda: next(generated))

    assert added == 3
    assert repository.stored == {"aaaaaaa", "bbbbbbb", "ccccccc", "ddddddd"}


def test_t3_19_a_run_adds_100_keys_by_default():
    assert DEFAULT_KEY_COUNT == 100
    assert parse_arguments([]).count == 100
    assert parse_arguments(["--count", "5"]).count == 5


@pytest.mark.parametrize("count", ["0", "-1", "abc", "1.5"])
def test_t3_19_an_invalid_count_is_rejected(count):
    with pytest.raises(SystemExit):
        parse_arguments(["--count", count])
