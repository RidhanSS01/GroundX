import asyncio
from collections.abc import AsyncGenerator


async def pace_tokens(
    token_stream: AsyncGenerator[str, None],
    chunk_size: int = 80,
    interval_ms: int = 50,
) -> AsyncGenerator[str, None]:
    buffer = ""
    stream_done = False
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def fill_queue():
        nonlocal stream_done
        async for token in token_stream:
            await queue.put(token)
        await queue.put(None)
        stream_done = True

    filler = asyncio.create_task(fill_queue())

    try:
        while True:
            try:
                item = await asyncio.wait_for(
                    queue.get(), timeout=interval_ms / 1000
                )
                if item is None:
                    if buffer:
                        yield buffer
                    return
                buffer += item
            except asyncio.TimeoutError:
                pass

            if len(buffer) >= chunk_size:
                yield buffer
                buffer = ""
                await asyncio.sleep(interval_ms / 1000)
            elif stream_done and queue.empty():
                if buffer:
                    yield buffer
                return
            elif buffer and queue.empty():
                yield buffer
                buffer = ""
                await asyncio.sleep(interval_ms / 1000)
    finally:
        filler.cancel()
        try:
            await filler
        except asyncio.CancelledError:
            pass


async def pace_cached_text(
    text: str,
    chunk_size: int = 80,
    interval_ms: int = 50,
) -> AsyncGenerator[str, None]:
    for i in range(0, len(text), chunk_size):
        yield text[i:i + chunk_size]
        if i + chunk_size < len(text):
            await asyncio.sleep(interval_ms / 1000)
