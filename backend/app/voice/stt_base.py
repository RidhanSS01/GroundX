from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Transcript:
    text: str
    audio_ms: float
    model: str
    latency_ms: float


class STTAdapter(ABC):
    name: str = ""

    @abstractmethod
    async def transcribe(self, pcm: bytes, sample_rate: int) -> Transcript:
        """Speech to text for one utterance (PCM s16le mono). English only."""

    async def aclose(self) -> None:
        return None
