class InvalidRequest(Exception):
    """The request headers or body are not acceptable."""


class InvalidLongUrl(Exception):
    """The long URL fails validation. The message says why."""


class KeyServiceError(Exception):
    """The key service could not provide a usable key."""


class ShortCodeUnavailable(Exception):
    """The key service handed out a short code that is already stored."""


class UrlStoreUnavailable(Exception):
    """The URL could not be confirmed as stored."""


class WriteOutcomeUnknown(Exception):
    """A write was not confirmed. It may or may not have been applied."""


class UrlNotFound(Exception):
    """No URL is stored for the short code."""


class RedirectUnavailable(Exception):
    """The long URL could not be looked up. Retrying later may work."""


class UrlListUnavailable(Exception):
    """The list of URLs could not be read."""
