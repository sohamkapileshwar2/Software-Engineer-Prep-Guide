from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.repositories.in_memory_note_repository import InMemoryNoteRepository
from tests.fakes import SequentialIdGenerator


@pytest.fixture
def repository() -> InMemoryNoteRepository:
    return InMemoryNoteRepository()


@pytest.fixture
def client(repository: InMemoryNoteRepository) -> Iterator[TestClient]:
    app = create_app(repository=repository, id_generator=SequentialIdGenerator())
    with TestClient(app) as test_client:
        yield test_client
