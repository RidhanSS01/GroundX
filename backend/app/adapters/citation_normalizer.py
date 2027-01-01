"""Rewrites model-specific citation marks to the [n] form the UI links.

Some models (gpt-oss) cite as 【1†L9-L14】 or 【1】. This turns both into [1]. Streaming-safe: a
candidate that starts with 【 is held until it either completes (】) or can no longer be a citation,
so a mark split across chunks is still rewritten and unrelated 【 text passes through unchanged.
"""
import re

OPEN, CLOSE = "【", "】"
MAX_LEN = 64
_FULL = re.compile(r"^【(\d{1,2})(?:†[^】\n]*)?】$")
_PREFIX = re.compile(r"^【\d{0,2}(?:†[^】\n]*)?$")


class CitationNormalizer:
    def __init__(self):
        self._pending: str | None = None

    def feed(self, chunk: str) -> str:
        out: list[str] = []
        queue = list(chunk)
        while queue:
            ch = queue.pop(0)
            if self._pending is None:
                if ch == OPEN:
                    self._pending = ch
                else:
                    out.append(ch)
                continue

            candidate = self._pending + ch
            if ch == CLOSE:
                match = _FULL.match(candidate)
                out.append(f"[{match.group(1)}]" if match else candidate)
                self._pending = None
            elif len(candidate) <= MAX_LEN and _PREFIX.match(candidate):
                self._pending = candidate
            else:
                # Not a citation. Emit the opener and rescan the rest, which may itself start one.
                out.append(OPEN)
                self._pending = None
                queue = list(candidate[1:]) + queue
        return "".join(out)

    def flush(self) -> str:
        pending, self._pending = self._pending, None
        return pending or ""

    @staticmethod
    def normalize_once(text: str) -> str:
        # Same state machine as streaming, so the two paths cannot disagree.
        n = CitationNormalizer()
        return n.feed(text) + n.flush()
