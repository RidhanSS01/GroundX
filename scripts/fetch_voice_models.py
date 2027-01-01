#!/usr/bin/env python3
"""Download the Kokoro speech-synthesis model files into data/models/kokoro/ (about 120 MB, once).

    python scripts/fetch_voice_models.py

Files come from the kokoro-onnx project's GitHub release "model-files-v1.0" and are checked against the
SHA-256 of the copies GroundX was developed and tested with. The Whisper models (faster-whisper base.en,
used only when Groq is unavailable) and the Silero VAD weights (inside the silero-vad package) download
or ship themselves; nothing else is needed.
"""
import hashlib
import os
import sys

import httpx

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    target = os.path.join(ROOT, "data", "models", "kokoro")
    os.makedirs(target, exist_ok=True)
    for name, expected in FILES.items():
        path = os.path.join(target, name)
        if os.path.exists(path) and sha256(path) == expected:
            print(f"{name}: already present")
            continue
        print(f"{name}: downloading...", flush=True)
        tmp = path + ".part"
        with httpx.stream("GET", BASE + name, follow_redirects=True, timeout=120) as response:
            response.raise_for_status()
            with open(tmp, "wb") as f:
                for block in response.iter_bytes(1 << 20):
                    f.write(block)
        if sha256(tmp) != expected:
            os.remove(tmp)
            print(f"{name}: checksum mismatch, file discarded", file=sys.stderr)
            return 1
        os.replace(tmp, path)
        print(f"{name}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
