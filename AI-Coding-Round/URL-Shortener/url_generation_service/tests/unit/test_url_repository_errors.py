from datetime import datetime, timezone

import pytest
from cassandra import OperationTimedOut, WriteFailure, WriteTimeout, WriteType
from cassandra.connection import ConnectionException
from cassandra.policies import FallthroughRetryPolicy
from cassandra.protocol import ErrorMessage

from app.domain.url import Url
from app.errors import WriteOutcomeUnknown
from app.repositories.cassandra_url_repository import CassandraUrlRepository

URL = Url("abc1234", 1, 123, datetime(2026, 10, 9, tzinfo=timezone.utc), "https://example.com")


class StubStatement:
    pass


class FailingSession:
    def __init__(self, error: Exception) -> None:
        self._error = error

        self.executed: list[StubStatement] = []

    def prepare(self, query: str) -> StubStatement:
        return StubStatement()

    def execute(self, statement, parameters):
        self.executed.append(statement)
        raise self._error


def server_error(code: int) -> ErrorMessage:
    return ErrorMessage(code=code, message="failed", info=None)


@pytest.mark.parametrize(
    "error",
    [
        WriteTimeout("timed out", write_type=WriteType.CAS),
        WriteFailure("failed"),
        OperationTimedOut(),
        ConnectionException("connection lost"),
        server_error(0x1700),  # CAS write unknown, which the driver has no class for.
    ],
)
def test_t2_15_unconfirmed_insert_raises_write_outcome_unknown(error):
    repository = CassandraUrlRepository(FailingSession(error))

    with pytest.raises(WriteOutcomeUnknown):
        repository.insert_if_absent(URL)


def test_t2_15_other_server_errors_are_not_changed():
    error = server_error(0x2200)  # Invalid query.
    repository = CassandraUrlRepository(FailingSession(error))

    with pytest.raises(ErrorMessage) as raised:
        repository.insert_if_absent(URL)

    assert raised.value is error


def test_t2_15_conditional_insert_is_never_retried_by_the_driver():
    session = FailingSession(OperationTimedOut())

    with pytest.raises(WriteOutcomeUnknown):
        CassandraUrlRepository(session).insert_if_absent(URL)

    assert isinstance(session.executed[0].retry_policy, FallthroughRetryPolicy)
