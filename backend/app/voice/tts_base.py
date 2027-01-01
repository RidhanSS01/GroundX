from abc import ABC, abstractmethod


class TTSAdapter(ABC):
    name: str = ""
    voice: str = ""
    speed: float = 1.0
    sample_rate: int = 24000

    @abstractmethod
    async def synthesize(self, text: str) -> bytes:
        """The spoken text as PCM s16le mono at `sample_rate`."""

    def cache_identity(self) -> str:
        """What besides the text decides the audio: part of the cache key."""
        return f"{self.name}|{self.voice}|{self.speed}|{self.sample_rate}"

    async def aclose(self) -> None:
        return None
