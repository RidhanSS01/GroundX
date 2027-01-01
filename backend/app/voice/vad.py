"""Voice-activity engines: speech probability for one 512-sample (32 ms at 16 kHz) window.

`SileroVAD` is the real engine (the ONNX model that ships inside the silero-vad package).
`EnergyVAD` is the fake engine used when VOICE_MODE=fake: loudness above a level counts as speech, so
tests and the e2e stack can drive the pipeline with generated tones. `FakeVAD` replays a script.
"""
from collections.abc import Sequence
from typing import Protocol

import numpy as np

WINDOW_SAMPLES = 512        # what Silero needs at 16 kHz
SAMPLE_RATE = 16000


class VADEngine(Protocol):
    def reset(self) -> None: ...

    def probability(self, window: np.ndarray) -> float:
        """Speech probability (0..1) for exactly WINDOW_SAMPLES float32 samples in [-1, 1]."""
        ...


class SileroVAD:
    """One instance per session: the model keeps recurrent state between windows."""

    def __init__(self):
        import torch
        from silero_vad import load_silero_vad

        self._torch = torch
        self._model = load_silero_vad(onnx=True)

    def reset(self) -> None:
        self._model.reset_states()

    def probability(self, window: np.ndarray) -> float:
        return float(self._model(self._torch.from_numpy(window), SAMPLE_RATE))


class EnergyVAD:
    """Fake engine: a window is speech when its RMS exceeds `level` (generated tones are far above it)."""

    def __init__(self, level: float = 0.02):
        self.level = level

    def reset(self) -> None:
        pass

    def probability(self, window: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(window)))) if len(window) else 0.0
        return 1.0 if rms > self.level else 0.0


class FakeVAD:
    """Replays a scripted pattern, one entry per window: True/False or a probability.

    After the script runs out it keeps returning `default` (silence unless told otherwise)."""

    def __init__(self, script: Sequence[bool | float] = (), default: float = 0.0):
        self.script = list(script)
        self.default = default
        self._i = 0

    def reset(self) -> None:
        self._i = 0

    def probability(self, window: np.ndarray) -> float:
        if self._i < len(self.script):
            value = self.script[self._i]
        else:
            value = self.default
        self._i += 1
        return 1.0 if value is True else 0.0 if value is False else float(value)

    @staticmethod
    def pattern(spec: str) -> list[bool]:
        """'S' = speech, '.' = silence, one char per 32 ms window: FakeVAD.pattern('..SSSSSSSS......')"""
        return [c == "S" for c in spec if c in "S."]


def make_vad(engine: str) -> VADEngine:
    if engine == "silero":
        return SileroVAD()
    if engine == "fake":
        return EnergyVAD()
    raise ValueError(f"unknown VAD engine {engine!r}")
