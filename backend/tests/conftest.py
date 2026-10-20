import asyncio
import sys
import os

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def fake_clock():
    """Injectable clock for deterministic time in tests."""
    class FakeClock:
        def __init__(self):
            self._time = 1000000.0

        def __call__(self):
            return self._time

        def advance(self, seconds: float):
            self._time += seconds

    return FakeClock()


@pytest.fixture
def fake_redis():
    """fakeredis instance with Lua scripting support."""
    import fakeredis.aioredis
    return fakeredis.aioredis.FakeRedis()
