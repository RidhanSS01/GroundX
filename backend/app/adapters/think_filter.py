"""Streaming-safe reasoning-tag filter.

State machine that consumes stream chunks and emits only the text outside
<tag>...</tag> blocks for every configured tag (default: ["think"]). Handles tags split across
chunks, several blocks, mixed tags, unclosed blocks, and innocent `<` in normal text like `a < b`.
Tags come from `reasoning.inline_tags` in config/models.yaml, so a model that wraps its reasoning
in `<thought>` is handled by configuration, not code.
"""
import re

DEFAULT_TAGS = ("think",)
_TAG_RE = re.compile(r"^[a-z][a-z0-9_-]*$")


def validate_tags(tags) -> list[str]:
    if not isinstance(tags, (list, tuple)) or not tags:
        raise ValueError("inline_tags must be a non-empty list of tag names")
    for tag in tags:
        if not isinstance(tag, str) or not _TAG_RE.match(tag):
            raise ValueError(f"invalid inline tag {tag!r}: use lowercase letters, digits, '-' or '_'")
    return list(tags)


def _partial_suffix_len(buffer: str, markers: list[str]) -> int:
    """Length of the longest buffer suffix that is a proper prefix of any marker."""
    best = 0
    for marker in markers:
        for plen in range(min(len(marker) - 1, len(buffer)), best, -1):
            if buffer.endswith(marker[:plen]):
                best = plen
                break
    return best


class ThinkTagFilter:
    def __init__(self, tags=DEFAULT_TAGS):
        self._tags = list(tags)
        self._opens = {f"<{t}>": f"</{t}>" for t in self._tags}
        self._inside_close: str | None = None
        self._buffer = ""
        self._answer_started = False
        self.reasoning_unclosed = False

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        out_parts: list[str] = []

        while self._buffer:
            if self._inside_close is not None:
                close = self._inside_close
                pos = self._buffer.find(close)
                if pos == -1:
                    # discard reasoning text, keeping only a possible partial closing tag
                    keep = _partial_suffix_len(self._buffer, [close])
                    self._buffer = self._buffer[len(self._buffer) - keep:] if keep else ""
                    break
                self._buffer = self._buffer[pos + len(close):]
                self._inside_close = None
                continue

            first_pos, first_open = -1, None
            for open_marker in self._opens:
                p = self._buffer.find(open_marker)
                if p != -1 and (first_pos == -1 or p < first_pos):
                    first_pos, first_open = p, open_marker

            if first_open is None:
                hold = _partial_suffix_len(self._buffer, list(self._opens))
                safe = self._buffer[: len(self._buffer) - hold]
                if safe:
                    out_parts.append(safe)
                self._buffer = self._buffer[len(self._buffer) - hold:] if hold else ""
                break

            if first_pos > 0:
                out_parts.append(self._buffer[:first_pos])
            self._inside_close = self._opens[first_open]
            self._buffer = self._buffer[first_pos + len(first_open):]

        result = "".join(out_parts)
        if not self._answer_started and result:
            result = result.lstrip("\n\r ")
            if result:
                self._answer_started = True
        return result

    def flush(self) -> str:
        if self._inside_close is not None:
            self.reasoning_unclosed = True
            self._buffer = ""
            return ""
        remaining = self._buffer
        self._buffer = ""
        if not self._answer_started and remaining:
            remaining = remaining.lstrip("\n\r ")
        return remaining

    @staticmethod
    def strip_once(text: str, tags=DEFAULT_TAGS) -> str:
        f = ThinkTagFilter(tags)
        result = f.feed(text)
        result += f.flush()
        return result
