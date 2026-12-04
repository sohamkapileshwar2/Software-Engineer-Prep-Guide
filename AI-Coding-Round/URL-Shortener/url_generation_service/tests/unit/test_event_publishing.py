import logging
from unittest.mock import Mock

import pytest
from confluent_kafka import KafkaException

from app.clients.cache import CachedUrl
from app.clients.event_publisher import KafkaEventPublisher
from app.domain.click_event import MalformedClickEvent, decode_click, encode_click
from app.errors import RedirectUnavailable, UrlNotFound
from tests.factories import StubCache, StubPublisher, StubUrlRepository, make_redirect_service, make_url


def test_t5_1_a_successful_redirect_publishes_one_event_with_the_url_id():
    publisher = StubPublisher()
    service = make_redirect_service(StubUrlRepository([make_url()]), publisher=publisher)

    service.resolve("abc1234")

    assert publisher.published == [42]


def test_t5_1_a_cache_hit_publishes_too():
    cache = StubCache()
    cache.entries["abc1234"] = CachedUrl(7, "https://x.example")
    publisher = StubPublisher()

    make_redirect_service(cache=cache, publisher=publisher).resolve("abc1234")
    make_redirect_service(cache=cache, publisher=publisher).resolve("abc1234")

    assert publisher.published == [7, 7]


def test_t5_1_the_kafka_event_has_the_url_id_and_no_key():
    producer = Mock()
    publisher = KafkaEventPublisher(producer, "clicks")

    publisher.publish_click(42)

    args, kwargs = producer.produce.call_args
    assert args == ("clicks", b'{"urlId": 42}')
    assert "key" not in kwargs
    producer.poll.assert_called_once_with(0)


def test_t5_2_a_404_or_503_publishes_nothing():
    publisher = StubPublisher()

    with pytest.raises(UrlNotFound):
        make_redirect_service(publisher=publisher).resolve("zzzzzzz")
    with pytest.raises(RedirectUnavailable):
        make_redirect_service(StubUrlRepository(error=RuntimeError("down")), publisher=publisher).resolve("abc1234")

    assert publisher.published == []


@pytest.mark.parametrize("error", [BufferError("full"), RuntimeError("broken")])
def test_t5_3_a_publisher_error_still_resolves(error):
    service = make_redirect_service(StubUrlRepository([make_url()]), publisher=StubPublisher(error))

    assert service.resolve("abc1234").external_id == 42


def test_t5_3_a_full_buffer_raises_at_once_and_counts_a_drop(caplog):
    producer = Mock()
    producer.produce.side_effect = BufferError("queue full")
    publisher = KafkaEventPublisher(producer, "clicks")

    with caplog.at_level(logging.WARNING), pytest.raises(BufferError):
        publisher.publish_click(42)

    assert publisher.dropped_count == 1
    assert "Dropped a click event" in caplog.text
    producer.poll.assert_not_called()


def test_t5_3_a_kafka_error_counts_a_drop():
    producer = Mock()
    producer.produce.side_effect = KafkaException("broken")
    publisher = KafkaEventPublisher(producer, "clicks")

    with pytest.raises(KafkaException):
        publisher.publish_click(1)

    assert publisher.dropped_count == 1


def test_t5_3_a_failed_delivery_counts_a_drop():
    publisher = KafkaEventPublisher(Mock(), "clicks")

    publisher._delivered(None, Mock())
    assert publisher.dropped_count == 0
    publisher._delivered("timed out", Mock())
    assert publisher.dropped_count == 1


def test_a_click_event_round_trips():
    assert decode_click(encode_click(2**63 - 1)) == 2**63 - 1


@pytest.mark.parametrize(
    "raw", [None, b"", b"not json", b"[]", b"{}", b'{"urlId": "7"}', b'{"urlId": true}', b'{"urlId": -1}', b'{"urlId": 9223372036854775808}']
)
def test_a_malformed_click_event_is_rejected(raw):
    with pytest.raises(MalformedClickEvent):
        decode_click(raw)
