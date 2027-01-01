"""Small audio helpers: PCM s16le <-> float / WAV, resampling, and chunking for the wire."""
import io
import wave
from math import gcd

import numpy as np


def pcm_to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


def float_to_pcm(samples: np.ndarray) -> bytes:
    return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def pcm_ms(pcm: bytes, sample_rate: int) -> float:
    return len(pcm) / 2 / sample_rate * 1000


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_to_pcm(data: bytes) -> tuple[bytes, int]:
    """(PCM s16le mono, sample rate) from a WAV file's bytes. Stereo is averaged to mono."""
    with wave.open(io.BytesIO(data), "rb") as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        frames = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"only 16-bit WAV is supported, got {8 * width}-bit")
    if channels == 1:
        return frames, rate
    samples = np.frombuffer(frames, dtype="<i2").reshape(-1, channels).mean(axis=1)
    return samples.astype("<i2").tobytes(), rate


def resample(pcm: bytes, from_rate: int, to_rate: int) -> bytes:
    if from_rate == to_rate:
        return pcm
    from scipy.signal import resample_poly

    g = gcd(from_rate, to_rate)
    out = resample_poly(pcm_to_float(pcm), to_rate // g, from_rate // g)
    return float_to_pcm(out.astype(np.float32))


def chunk_pcm(pcm: bytes, sample_rate: int, chunk_ms: int = 100) -> list[bytes]:
    """Split PCM into pieces of about `chunk_ms`, never in the middle of a sample."""
    size = max(2, int(sample_rate * chunk_ms / 1000) * 2)
    return [pcm[i:i + size] for i in range(0, len(pcm), size)]
