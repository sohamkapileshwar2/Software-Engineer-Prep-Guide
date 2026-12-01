from collections.abc import Sequence
from typing import Protocol


class KeyRepository(Protocol):
    def add_keys(self, keys: Sequence[str]) -> int:
        """Store the keys that are not stored yet, and return how many were added."""
        ...

    def claim_batch(self, size: int) -> list[str]:
        """Mark up to `size` unused keys as used and return them."""
        ...

    def delete_used(self) -> int:
        """Delete the used keys, and return how many were deleted."""
        ...
