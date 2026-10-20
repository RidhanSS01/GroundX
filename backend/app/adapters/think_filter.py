"""Streaming-safe <think>...</think> tag filter.

State machine that consumes stream chunks and emits only text outside
<think>...</think> blocks. Handles tags split across chunks, multiple
blocks, unclosed blocks, and innocent `<` in normal text like `a < b`.
"""
import re


class ThinkTagFilter:
    _OPEN = "<think>"
    _CLOSE = "</think>"

    def __init__(self):
        self._inside = False
        self._buffer = ""
        self._answer_started = False
        self.reasoning_unclosed = False

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        out_parts: list[str] = []

        while self._buffer:
            if self._inside:
                close_pos = self._buffer.find(self._CLOSE)
                if close_pos == -1:
                    if self._buffer.endswith(tuple(self._CLOSE[:i] for i in range(1, len(self._CLOSE)))):
                        break
                    self._buffer = ""
                    break
                self._inside = False
                after = self._buffer[close_pos + len(self._CLOSE):]
                self._buffer = after
                continue

            open_pos = self._buffer.find(self._OPEN)
            if open_pos == -1:
                for plen in range(len(self._OPEN) - 1, 0, -1):
                    if self._buffer.endswith(self._OPEN[:plen]):
                        safe = self._buffer[:-plen]
                        if safe:
                            out_parts.append(safe)
                        self._buffer = self._buffer[-plen:]
                        break
                else:
                    out_parts.append(self._buffer)
                    self._buffer = ""
                break

            if open_pos > 0:
                out_parts.append(self._buffer[:open_pos])
            self._inside = True
            self._buffer = self._buffer[open_pos + len(self._OPEN):]

        result = "".join(out_parts)
        if not self._answer_started and result:
            result = result.lstrip("\n\r ")
            if result:
                self._answer_started = True
        return result

    def flush(self) -> str:
        if self._inside:
            self.reasoning_unclosed = True
            self._buffer = ""
            return ""
        remaining = self._buffer
        self._buffer = ""
        if not self._answer_started and remaining:
            remaining = remaining.lstrip("\n\r ")
        return remaining

    @staticmethod
    def strip_once(text: str) -> str:
        f = ThinkTagFilter()
        result = f.feed(text)
        result += f.flush()
        return result
