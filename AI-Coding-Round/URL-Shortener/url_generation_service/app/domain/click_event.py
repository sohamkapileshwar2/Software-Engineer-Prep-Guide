import json


class MalformedClickEvent(Exception):
    """The message is not a click event."""


def encode_click(url_id: int) -> bytes:
    return json.dumps({"urlId": url_id}).encode()


def decode_click(raw: bytes | None) -> int:
    """Return the URL ID. Raises MalformedClickEvent."""
    try:
        url_id = json.loads(raw)["urlId"]
    except (ValueError, KeyError, TypeError) as error:
        raise MalformedClickEvent("The message is not a click event") from error
    # bool is an int subclass, and the column is a signed 64 bit integer.
    if not isinstance(url_id, int) or isinstance(url_id, bool) or not 0 <= url_id < 2**63:
        raise MalformedClickEvent("The URL ID is not a valid ID")
    return url_id
