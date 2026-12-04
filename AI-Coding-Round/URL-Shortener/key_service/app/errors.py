class NoKeyAvailable(Exception):
    """There is no unused key to hand out right now."""


class KeyStoreUnavailable(Exception):
    """The key store could not be reached."""
