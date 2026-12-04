import re
from typing import Protocol

import httpx2

from app.errors import KeyServiceError

KEY_PATTERN = re.compile(r"[0-9A-Za-z]{7}")


class KeyClient(Protocol):
    def get_key(self) -> str:
        """Return an unused short code. Raises KeyServiceError."""
        ...


class HttpKeyClient:
    """Expects an HTTP client with the key service as its base URL and a timeout."""

    def __init__(self, http: httpx2.Client) -> None:
        self._http = http

    def get_key(self) -> str:
        try:
            response = self._http.post("/key")
        except httpx2.HTTPError as error:
            raise KeyServiceError("The key service did not respond") from error
        if response.status_code != 200:
            raise KeyServiceError(f"The key service returned {response.status_code}")
        try:
            key = response.json()["uniqueKey"]
        except (ValueError, KeyError, TypeError) as error:
            raise KeyServiceError("The key service sent an unexpected body") from error
        # The key becomes part of a URL, so check it even though the service is ours.
        if not isinstance(key, str) or not KEY_PATTERN.fullmatch(key):
            raise KeyServiceError("The key service sent an invalid key")
        return key
