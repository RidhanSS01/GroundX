"""Streaming sentence splitter for speech.

A sentence ends at `. ! ?` followed by whitespace (or at a newline, which the speech filter uses for a
paragraph, list item or heading). It does not end at a decimal (`0.92`), an abbreviation (`e.g.`,
`vs.`, `Dr.`, an initial), or inside parentheses. Two rules exist for latency and robustness:

- the FIRST chunk may end at a comma, semicolon or colon once it has `first_chunk_min_words` words, and is
  cut at `first_chunk_max_words` words even without one, so speech starts sooner (time to first audio is
  set by how long the first chunk takes to synthesise, not by the first full sentence);
- a sentence with no end by `force_split_chars` is split at the last comma, else the last space.
"""
import re

ABBREVIATIONS = {
    "e.g", "i.e", "vs", "etc", "cetera", "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "fig", "eq", "no", "inc", "ltd",
    "cf", "al", "approx", "est", "dept", "min", "max", "ca", "u.s", "u.k",
}
_CLOSERS = ".!?\"')]”’»"
_WORD = re.compile(r"[A-Za-z0-9']+")


class SentenceSplitter:
    def __init__(self, first_chunk_min_words: int = 6, force_split_chars: int = 200, first_chunk_max_words: int = 12):
        self.first_chunk_min_words = first_chunk_min_words
        self.first_chunk_max_words = max(first_chunk_max_words, first_chunk_min_words)
        self.force_split_chars = force_split_chars
        self._buf = ""
        self._emitted = 0

    @property
    def emitted(self) -> int:
        return self._emitted

    def feed(self, text: str) -> list[str]:
        self._buf += text
        return self._drain(final=False)

    def flush(self) -> list[str]:
        out = self._drain(final=True)
        rest, self._buf = self._buf.strip(), ""
        if _speakable(rest):
            self._emitted += 1
            out.append(rest)
        return out

    @classmethod
    def split(cls, text: str, **kw) -> list[str]:
        s = cls(**kw)
        return s.feed(text) + s.flush()

    # -- internals -----------------------------------------------------------------------
    def _drain(self, final: bool) -> list[str]:
        out: list[str] = []
        while True:
            end = self._find_end(final)
            if end is None:
                break
            sentence, self._buf = self._buf[:end], self._buf[end:].lstrip(" \t")
            sentence = sentence.strip()
            if _speakable(sentence):
                self._emitted += 1
                out.append(sentence)
            if not self._buf:
                break
        return out

    def _find_end(self, final: bool) -> int | None:
        end = self._scan_boundary()
        if self._emitted == 0:
            cut = self._first_chunk_cut(self._buf)
            if cut is not None and (end is None or cut < end) and "(" not in self._buf[:cut]:
                return cut                       # the opening is already long: do not wait for its real end
        return end

    def _scan_boundary(self) -> int | None:
        buf = self._buf
        depth = 0
        for i, ch in enumerate(buf):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "\n":
                return i + 1
            elif ch in ".!?" and depth == 0:
                if ch == "." and i + 1 < len(buf) and buf[i + 1] in ".!?" and buf[i - 1:i] != ".":
                    continue                                   # the first of "..." or "?!": judge at the last one
                j = i
                while j + 1 < len(buf) and buf[j + 1] in _CLOSERS:
                    j += 1
                if j + 1 >= len(buf):
                    return None                                # cannot tell yet what follows
                if not buf[j + 1].isspace():
                    continue                                   # 0.92, e.g.,  U.S.A  — not an end
                if ch == "." and self._is_abbreviation(buf, i, j):
                    if self._needs_lookahead(buf, i, j):
                        nxt = buf[j + 1:].lstrip()
                        if not nxt:
                            return None
                        if nxt[0].isupper():
                            return j + 1
                    continue
                return j + 1
            elif ch in ",;:" and self._emitted == 0 and depth == 0 and i + 1 < len(buf) and buf[i + 1].isspace():
                if len(_WORD.findall(buf[:i])) >= self.first_chunk_min_words:
                    return i + 1                                # a short first chunk, to start speaking sooner
        if len(buf) >= self.force_split_chars:
            window = buf[:self.force_split_chars]
            cut = max(window.rfind(", "), -1)
            if cut < self.force_split_chars // 3:
                cut = window.rfind(" ")
            if cut > 0:
                return cut + 1
        return None

    def _first_chunk_cut(self, buf: str) -> int | None:
        """No comma yet but the opening is already long: cut after `first_chunk_max_words` words (at a space
        that is followed by more text, so the next chunk never starts with half a word)."""
        count = 0
        for m in re.finditer(r"\S+", buf):
            count += 1
            if count > self.first_chunk_max_words and m.start() > 0:
                return m.start()
        return None

    @staticmethod
    def _is_abbreviation(buf: str, dot: int, last: int) -> bool:
        start = dot
        while start > 0 and not buf[start - 1].isspace() and buf[start - 1] not in "(\"'[":
            start -= 1
        token = buf[start:dot].lower()
        if token in ABBREVIATIONS or token.rstrip(".") in ABBREVIATIONS:
            return True
        if len(token) == 1 and token.isalpha():                 # an initial: "J. Smith"
            return True
        return bool(re.fullmatch(r"(?:[a-z]\.)+[a-z]", token))  # "u.s", "e.g"

    @staticmethod
    def _needs_lookahead(buf: str, dot: int, last: int) -> bool:
        start = dot
        while start > 0 and not buf[start - 1].isspace():
            start -= 1
        return buf[start:dot].lower() in {"etc", "cetera", "al", "ca", "est", "no", "max", "min", "approx"}


def _speakable(text: str) -> bool:
    return any(c.isalnum() for c in text)
