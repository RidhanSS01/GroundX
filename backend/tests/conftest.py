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


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: uses real models (VAD, speech recognition, speech synthesis); run with RUN_SLOW=1")


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RUN_SLOW") == "1":
        return
    skip = pytest.mark.skip(reason="slow test with real models: set RUN_SLOW=1 to run it")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)
