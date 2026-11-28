"""Rules for client input.

Each function returns the problems it finds instead of raising, so that a caller
can report all of them at once.
"""

import re
import unicodedata

from app.domain.errors import FieldError

MAX_NOTE_LENGTH = 500
MAX_TAG_LENGTH = 30
MAX_TAGS = 100
MAX_SEARCH_TAGS = 50
DEFAULT_LIMIT = 10
MAX_LIMIT = 100
MAX_ID = 2**63 - 1

_ALLOWED_CONTROL_CHARACTERS = {"\n", "\t"}
_ID_PATTERN = re.compile(r"[0-9]{1,19}")
_LIMIT_PATTERN = re.compile(r"[0-9]{1,3}")
_UUID_PATTERN = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def validate_note(raw: str) -> tuple[str, list[FieldError]]:
    """Return the trimmed note and any problems with it."""
    note = raw.strip()
    if not note:
        return note, [FieldError("note", "Note must not be empty")]

    errors = []
    if len(note) > MAX_NOTE_LENGTH:
        errors.append(FieldError("note", f"Note must be at most {MAX_NOTE_LENGTH} characters"))
    if _has_forbidden_control_character(note):
        errors.append(FieldError("note", "Note must not contain control characters"))
    if _has_unpaired_surrogate(note):
        errors.append(FieldError("note", "Note must not contain unpaired surrogates"))
    return note, errors


def normalize_tag(raw: str) -> str:
    """Trim, collapse inner whitespace to one space, and case-fold."""
    return " ".join(raw.split()).casefold()


def validate_tags(
    raw_tags: list[str], *, field: str = "tags", max_count: int = MAX_TAGS
) -> tuple[list[str], list[FieldError]]:
    """Return the normalized, deduplicated tags and any problems with them."""
    tags: dict[str, None] = {}  # keeps first-seen order
    errors = []
    for index, raw in enumerate(raw_tags):
        tag = normalize_tag(raw)
        if not tag:
            errors.append(FieldError(f"{field}[{index}]", "Tag must not be empty"))
        elif len(tag) > MAX_TAG_LENGTH:
            message = f"Tag must be at most {MAX_TAG_LENGTH} characters"
            errors.append(FieldError(f"{field}[{index}]", message))
        elif _has_unpaired_surrogate(tag):
            message = "Tag must not contain unpaired surrogates"
            errors.append(FieldError(f"{field}[{index}]", message))
        else:
            tags[tag] = None

    if len(tags) > max_count:
        errors.append(FieldError(field, f"At most {max_count} tags are allowed"))
    return list(tags), errors


def validate_search_tags(raw_tags: list[str]) -> tuple[list[str], list[FieldError]]:
    """Search tags follow the same rules as note tags, under the `tag` parameter."""
    return validate_tags(raw_tags, field="tag", max_count=MAX_SEARCH_TAGS)


def validate_limit(raw: str | None) -> tuple[int, list[FieldError]]:
    if raw is None:
        return DEFAULT_LIMIT, []
    if _LIMIT_PATTERN.fullmatch(raw) and 1 <= int(raw) <= MAX_LIMIT:
        return int(raw), []
    message = f"Must be a whole number from 1 to {MAX_LIMIT}"
    return DEFAULT_LIMIT, [FieldError("limit", message)]


def validate_id(field: str, value: str) -> list[FieldError]:
    if _ID_PATTERN.fullmatch(value) and int(value) <= MAX_ID:
        return []
    return [FieldError(field, "Must be a string of digits within the 64-bit integer range")]


def validate_idempotency_key(raw: str | None) -> tuple[str | None, list[FieldError]]:
    """Return the key in lower case, so the same UUID always matches."""
    if raw is None:
        return None, [FieldError("Idempotency-Key", "Header is required")]

    key = raw.lower()
    if not _UUID_PATTERN.fullmatch(key):
        return None, [FieldError("Idempotency-Key", "Must be a UUID")]
    return key, []


def _has_unpaired_surrogate(text: str) -> bool:
    # JSON allows "\\ud800" on its own, but it cannot be encoded in a response.
    return any(unicodedata.category(character) == "Cs" for character in text)


def _has_forbidden_control_character(text: str) -> bool:
    return any(
        unicodedata.category(character) == "Cc" and character not in _ALLOWED_CONTROL_CHARACTERS
        for character in text
    )
