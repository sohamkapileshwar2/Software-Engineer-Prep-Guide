import secrets
import string
from dataclasses import dataclass

KEY_ALPHABET = string.digits + string.ascii_uppercase + string.ascii_lowercase
KEY_LENGTH = 7


@dataclass(frozen=True)
class Key:
    unique_key: str
    used: bool = False


def generate_key() -> str:
    """Return a random base62 key that is hard to guess."""
    return "".join(secrets.choice(KEY_ALPHABET) for _ in range(KEY_LENGTH))
