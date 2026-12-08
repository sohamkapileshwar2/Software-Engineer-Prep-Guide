import os
import sys

# Make project modules (trip_policy, provider, ...) importable from tests/.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest


@pytest.fixture
def frequent_thread_switches():
    # Default GIL switch interval is 5ms, so races almost never surface in a short test.
    # Switching every microsecond makes harmful interleavings likely.
    original = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    yield
    sys.setswitchinterval(original)
