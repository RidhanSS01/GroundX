import pytest

from app.adapters.errors import ProviderServerError
from app.services.pacer import pace_tokens


async def _tokens(items, then_raise=None):
    for t in items:
        yield t
    if then_raise:
        raise then_raise


@pytest.mark.asyncio
class TestPaceTokens:
    async def test_passes_all_tokens_through(self):
        out = [c async for c in pace_tokens(_tokens(["a", "b", "c"]), interval_ms=1)]
        assert "".join(out) == "abc"

    async def test_source_error_is_raised_after_buffered_tokens_are_delivered(self):
        got = []
        with pytest.raises(ProviderServerError, match="boom"):
            async for c in pace_tokens(
                _tokens(["par", "tial"], then_raise=ProviderServerError(500, "boom")),
                interval_ms=1,
            ):
                got.append(c)
        assert "".join(got) == "partial"

    async def test_error_before_any_token_is_raised(self):
        with pytest.raises(ProviderServerError):
            async for _ in pace_tokens(
                _tokens([], then_raise=ProviderServerError(500, "early")), interval_ms=1,
            ):
                pass
