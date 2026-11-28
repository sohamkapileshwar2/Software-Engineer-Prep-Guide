import itertools


class SequentialIdGenerator:
    """Predictable IDs for tests: "1", "2", "3", ..."""

    def __init__(self) -> None:
        self._ids = itertools.count(1)

    def new_id(self) -> str:
        return str(next(self._ids))
