from urllib.parse import urlsplit

from app.errors import InvalidLongUrl

MAX_LONG_URL_LENGTH = 2048


def validate_long_url(long_url: str, own_host: str) -> None:
    """Raise InvalidLongUrl unless the URL is safe to redirect to."""
    if len(long_url) > MAX_LONG_URL_LENGTH:
        raise InvalidLongUrl(f"longUrl must be at most {MAX_LONG_URL_LENGTH} characters")
    # URL parsers disagree about these, and line breaks could add response headers.
    if any(c.isspace() or not c.isprintable() or c == "\\" for c in long_url):
        raise InvalidLongUrl("longUrl must not contain spaces, backslashes or control characters")
    try:
        parts = urlsplit(long_url)
        parts.port  # Raises for a port that is not a number from 0 to 65535.
    except ValueError:
        raise InvalidLongUrl("longUrl is not a valid URL") from None
    if parts.scheme not in ("http", "https"):
        raise InvalidLongUrl("longUrl must use http or https")
    if not parts.hostname:
        raise InvalidLongUrl("longUrl must include a host")
    # `hostname` is lower case and has no port. A trailing dot names the same host.
    if parts.hostname.rstrip(".") == own_host.lower().rstrip("."):
        raise InvalidLongUrl("longUrl cannot point to this service's own domain")
