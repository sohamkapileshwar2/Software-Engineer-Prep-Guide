import logging

import pytest

from app.domain.click_event import encode_click
from app.workers.click_aggregator import MAX_ATTEMPTS, ClickAggregator, FlushFailed
from tests.factories import StubClickRepository


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def make_aggregator(repository=None, max_messages=50_000, flush_seconds=5.0, clock=None, sleeps=None):
    repository = repository or StubClickRepository()
    aggregator = ClickAggregator(
        repository,
        max_messages=max_messages,
        flush_seconds=flush_seconds,
        clock=clock or Clock(),
        sleep=(sleeps if sleeps is not None else []).append,
    )
    return aggregator, repository


def add_clicks(aggregator, *url_ids):
    for url_id in url_ids:
        aggregator.add(encode_click(url_id))


def test_t5_4_repeated_clicks_become_one_increment_with_the_summed_delta():
    aggregator, repository = make_aggregator()

    add_clicks(aggregator, 1, 1, 2, 1, 1)
    aggregator.flush()

    assert sorted(repository.calls) == [(1, 4), (2, 1)]


def test_t5_5_a_batch_flushes_at_the_size_limit():
    aggregator, _ = make_aggregator(max_messages=3)

    add_clicks(aggregator, 1, 2)
    assert not aggregator.should_flush()
    add_clicks(aggregator, 3)
    assert aggregator.should_flush()


def test_t5_5_a_batch_flushes_at_the_time_limit():
    clock = Clock()
    aggregator, _ = make_aggregator(flush_seconds=5, clock=clock)

    assert not aggregator.should_flush()  # Nothing to flush, however late.
    clock.now = 100
    add_clicks(aggregator, 1)
    clock.now = 104.9
    assert not aggregator.should_flush()
    clock.now = 105
    assert aggregator.should_flush()


def test_t5_5_a_flush_starts_a_new_batch():
    clock = Clock()
    aggregator, repository = make_aggregator(max_messages=2, flush_seconds=5, clock=clock)
    add_clicks(aggregator, 1, 1)
    aggregator.flush()

    assert not aggregator.should_flush()
    add_clicks(aggregator, 1)
    aggregator.flush()

    assert repository.calls == [(1, 2), (1, 1)]


def test_t5_6_a_failed_flush_raises_so_the_caller_does_not_commit():
    aggregator, _ = make_aggregator(StubClickRepository({1: 99}))
    add_clicks(aggregator, 1)

    with pytest.raises(FlushFailed):
        aggregator.flush()

    assert aggregator.message_count == 1  # The batch is kept for another try.


def test_t5_7_a_failed_increment_is_retried_without_repeating_the_successful_ones():
    sleeps = []
    repository = StubClickRepository({2: 1})
    aggregator, _ = make_aggregator(repository, sleeps=sleeps)
    add_clicks(aggregator, 1, 1, 2, 3)

    aggregator.flush()

    assert repository.counts == {1: 2, 2: 1, 3: 1}
    assert sorted(repository.calls) == [(1, 2), (2, 1), (2, 1), (3, 1)]
    assert len(sleeps) == 1


def test_t5_7_gives_up_after_the_attempt_limit_and_a_later_flush_continues_with_the_failures_only():
    sleeps = []
    repository = StubClickRepository({2: MAX_ATTEMPTS})
    aggregator, _ = make_aggregator(repository, sleeps=sleeps)
    add_clicks(aggregator, 1, 2)

    with pytest.raises(FlushFailed):
        aggregator.flush()
    assert len(sleeps) == MAX_ATTEMPTS - 1
    assert repository.counts == {1: 1}

    aggregator.flush()

    assert repository.counts == {1: 1, 2: 1}
    assert repository.calls.count((1, 1)) == 1


def test_t5_9_a_malformed_message_is_skipped_and_logged(caplog):
    aggregator, repository = make_aggregator()

    with caplog.at_level(logging.WARNING):
        aggregator.add(b"garbage")
        add_clicks(aggregator, 5)
        aggregator.add(None)
    aggregator.flush()

    assert repository.counts == {5: 1}
    assert caplog.text.count("malformed") == 2


def test_malformed_messages_still_count_toward_the_batch_so_their_offsets_commit():
    aggregator, _ = make_aggregator(max_messages=2)

    aggregator.add(b"garbage")
    aggregator.add(b"garbage")

    assert aggregator.should_flush()
    aggregator.flush()  # Nothing to write.
    assert aggregator.message_count == 0


def test_reset_forgets_the_batch():
    aggregator, repository = make_aggregator()
    add_clicks(aggregator, 1)

    aggregator.reset()
    aggregator.flush()

    assert repository.calls == []
