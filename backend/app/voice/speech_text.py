"""From a streamed markdown answer to text worth speaking.

The screen gets the full markdown; the speaker gets only what sounds right out loud:

- code blocks are dropped, and the assistant says once that the code is on screen
- citation marks `[1]`, `[1][2]`, `[1, 2]` are dropped; markdown symbols are stripped; links keep their text
- complexity and symbols are spoken: `O(n log n)` -> "O of n log n", `O(V·E)` -> "O of V times E",
  `->` -> "to", `e.g.` -> "for example", `vs.` -> "versus", `n^2` -> "n squared"

It works on a stream. Text is only released up to the last whitespace, and never from inside an
unfinished construct (an open `[`, `<`, or `O(`), so a mark split across chunks is handled the same
as one that arrives whole. A single "\n" in the output is a hard boundary (end of a paragraph, list
item or heading) which the sentence splitter honours.
"""
import re

CODE_ON_SCREEN = "I've put the code on screen."
MAX_HOLD = 400                       # give up waiting for a construct to close after this many characters

_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_FENCE_ANYWHERE = re.compile(r"```|~~~")
_CLAUSE_END = re.compile(r"[.!?,;:]\s|\n")
_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+")
_BULLET = re.compile(r"^[ \t]*(?:[-*+•]|\d{1,3}[.)])[ \t]+")
_QUOTE = re.compile(r"^[ \t]*>+[ \t]?")
_TABLE_RULE = re.compile(r"^[ \t]*\|?[ \t]*:?-{2,}:?[ \t]*(\|[ \t]*:?-{2,}:?[ \t]*)*\|?[ \t]*$")
_HR = re.compile(r"^[ \t]*([-*_])([ \t]*\1){2,}[ \t]*$")

_HTML = re.compile(r"<!--.*?-->|</?[A-Za-z][^<>]{0,80}>")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_CITATION = re.compile(r"[ \t]*\[\d{1,2}(?:[ \t]*,[ \t]*\d{1,2})*\]")
_BRACKETED = re.compile(r"\[([^\]]*)\]")
_URL = re.compile(r"https?://[^\s)\]>]+")
_COMPLEXITY = re.compile(r"\b([OΘΩ])\(((?:[^()]|\([^()]*\)){1,80})\)")

_ABBREVIATIONS = [
    (re.compile(r"\be\.g\.,?", re.I), "for example,"), (re.compile(r"\bi\.e\.,?", re.I), "that is,"),
    (re.compile(r"\bvs\.?(?=\s|$)", re.I), "versus"), (re.compile(r"\betc\.", re.I), "et cetera."),
    (re.compile(r"\bw/o\b", re.I), "without"), (re.compile(r"\bw/(?=\s)", re.I), "with"),
    (re.compile(r"\bapprox\.", re.I), "approximately"), (re.compile(r"\bcf\.", re.I), "compare"),
]
_OPERATORS = [
    (re.compile(r"\s*(?:->|→|⟶)\s*"), " to "), (re.compile(r"\s*=>\s*"), " gives "),
    (re.compile(r"\s*(?:<=|≤)\s*"), " less than or equal to "), (re.compile(r"\s*(?:>=|≥)\s*"), " greater than or equal to "),
    (re.compile(r"\s*(?:!=|≠)\s*"), " not equal to "), (re.compile(r"\s*==\s*"), " equals "),
    (re.compile(r"\s*&&\s*"), " and "), (re.compile(r"\s*\|\|\s*"), " or "),
    (re.compile(r"\s+<\s+"), " less than "), (re.compile(r"\s+>\s+"), " greater than "),
    (re.compile(r"\s+=\s+"), " equals "), (re.compile(r"\s+\+\s+"), " plus "), (re.compile(r"\s+\*\s+"), " times "),
    (re.compile(r"\s*[×·]\s*"), " times "), (re.compile(r"\s*÷\s*"), " divided by "),
    (re.compile(r"(?<=\d)\s*%"), " percent"), (re.compile(r"√\s*"), "square root of "),
    (re.compile(r"\b(\w)\^2\b"), r"\1 squared"), (re.compile(r"\b(\w)\^3\b"), r"\1 cubed"),
    (re.compile(r"\b(\w)²"), r"\1 squared"), (re.compile(r"\b(\w)³"), r"\1 cubed"),
    (re.compile(r"\b(\w+)\^(\w+)\b"), r"\1 to the \2"), (re.compile(r"(?<![\w.])~(?=\d)"), "about "),
    (re.compile(r"\s&\s"), " and "),
]
_NUMBER_WORDS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine"}
_GREEK = {"O": "O", "Θ": "Theta", "Ω": "Omega"}


def _speak_expression(expr: str) -> str:
    """The inside of O(...): `n log n`, `V·E`, `n^2`, `n!`, `V + E`, `1`."""
    s = expr.strip()
    s = re.sub(r"\blog\s*[_₂]?2\b", "log base two of", s) if False else s
    for pattern, repl in _OPERATORS:
        s = pattern.sub(repl, s)
    s = re.sub(r"\b(\w+)!", r"\1 factorial", s)
    s = re.sub(r"(?<=\w)\*(?=\w)", " times ", s)
    s = re.sub(r"(?<=\w)\+(?=\w)", " plus ", s)
    s = re.sub(r"\b([0-9])\b", lambda m: _NUMBER_WORDS[m.group(1)], s)
    return re.sub(r"\s+", " ", s).strip()


_SYMBOLS = [
    (re.compile("[\u2010\u2011\u2012]"), "-"),                      # non-breaking and figure hyphens: plain hyphen
    (re.compile(r"(?<=\d)\s*[\u2013\u2014]\s*(?=\d)"), " to "),      # 1–5 -> 1 to 5
    (re.compile(r"\s*[\u2013\u2014]\s*"), ", "),                     # a dash used as a pause -> a comma's pause
    (re.compile("\u2212"), " minus "),                                # the Unicode minus sign: V − 1 -> V minus 1
    (re.compile("\u2248"), " about "), (re.compile("\u221e"), " infinity "), (re.compile("\u2208"), " in "),
    (re.compile("\u00b1"), " plus or minus "), (re.compile("\u2026"), "..."),
]


def speak_inline(text: str) -> str:
    """Markdown and symbols to speech, for text that is complete (no construct split in the middle)."""
    for pattern, repl in _SYMBOLS:
        text = pattern.sub(repl, text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = _HTML.sub("", text)
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _CITATION.sub("", text)
    text = _BRACKETED.sub(r"\1", text)
    text = _URL.sub("a link", text)
    text = _COMPLEXITY.sub(lambda m: f"{_GREEK[m.group(1)]} of {_speak_expression(m.group(2))}", text)
    for pattern, repl in _ABBREVIATIONS:
        text = pattern.sub(repl, text)
    for pattern, repl in _OPERATORS:
        text = pattern.sub(repl, text)
    text = re.sub(r"(\*\*|__|~~)", "", text)
    text = re.sub(r"(?<![\w*_])[*_]{1,3}(?=\S)|(?<=\S)[*_]{1,3}(?![\w*_])", "", text)
    text = text.replace("`", "")
    text = re.sub(r"[ \t]{2,}", " ", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


class SpeechTextFilter:
    def __init__(self):
        self._buf = ""
        self._in_fence = False
        self._line_start = True
        self._said_code = False
        self._last_block = False         # the line just written was a heading / list item / table row
        self._line_text = False          # the current line has produced some speech already
        self._ends_nl = True             # the last thing written was a hard boundary (or nothing yet)
        self._owed_space = False         # a line wrapped inside a paragraph: a space is owed before the next word

    @property
    def said_code(self) -> bool:
        return self._said_code

    def feed(self, chunk: str) -> str:
        self._buf += chunk
        return self._drain(final=False)

    def flush(self) -> str:
        out = self._drain(final=True)
        self._in_fence = False
        return out

    @classmethod
    def process(cls, text: str) -> str:
        f = cls()
        return f.feed(text) + f.flush()

    # -- internals -----------------------------------------------------------------------
    def _drain(self, final: bool) -> str:
        out: list[str] = []
        while True:
            if self._in_fence:
                if not self._skip_fence_lines(final):
                    break
                continue
            cut = len(self._buf) if final else self._safe_cut()
            if cut <= 0:
                break
            segment, self._buf = self._buf[:cut], self._buf[cut:]
            out.append(self._lines(segment))
            if self._in_fence:
                continue                             # _lines pushed what followed the fence line back into the buffer
            if not self._buf:
                break
        return "".join(out)

    def _skip_fence_lines(self, final: bool) -> bool:
        """Discard code lines until the closing fence. True when the fence closed and normal text resumes."""
        while "\n" in self._buf or (final and self._buf):
            line, sep, rest = self._buf.partition("\n")
            self._buf = rest
            m = _FENCE.match(line)
            if m:
                self._in_fence = False
                tail = line[m.end():].strip()          # text after the closing fence on its own line resumes as speech
                self._buf = (tail + sep + rest) if tail else rest
                self._line_start = not tail
                self._owed_space = False
                self._line_text = False
                return True
            if not sep:
                break
        if final:
            self._buf = ""
        return False

    def _safe_cut(self) -> int:
        """How much of the buffer may be processed now.

        Text is released only up to a clause boundary (punctuation + whitespace, or a newline), never in
        the middle of one: spoken forms such as " * " -> "times" or "x -> y" span several words, and a
        mark that is split across chunks must be seen whole. Sentences are only complete at such a
        boundary anyway, so this costs the first spoken sentence nothing. A clause that runs on for
        160+ characters is released at the last space instead."""
        buf = self._buf
        cut = 0
        for m in _CLAUSE_END.finditer(buf):
            cut = m.end()
        if cut == 0 and len(buf) >= 160:
            cut = buf.rfind(" ") + 1
        if cut <= 0:
            return 0
        hold = self._open_construct_start(buf, cut)
        if hold is not None and len(buf) - hold < MAX_HOLD:
            cut = max(buf.rfind(" ", 0, hold), buf.rfind("\n", 0, hold)) + 1
            # fall back to the last clause boundary before the construct
            earlier = [m.end() for m in _CLAUSE_END.finditer(buf[:hold])]
            cut = earlier[-1] if earlier else 0
        return max(cut, 0)

    @staticmethod
    def _open_construct_start(buf: str, cut: int) -> int | None:
        """Start of a `[...`, `[..](...`, `<...` or `O(...` that is not closed inside buf[:cut]."""
        starts = []
        i = buf.rfind("[", 0, cut)
        if i >= 0 and "]" not in buf[i:cut]:
            starts.append(i)
        elif i >= 0 and buf[i:cut].count("](") and not buf[i:cut].rstrip().endswith(")") and ")" not in buf[buf.find("](", i):cut]:
            starts.append(i)
        j = buf.rfind("<", 0, cut)
        if j >= 0 and ">" not in buf[j:cut] and re.match(r"<[A-Za-z/!]", buf[j:j + 2]):
            starts.append(j)
        for m in re.finditer(r"[OΘΩ]\(", buf[:cut]):
            seg = buf[m.start():cut]
            if seg.count("(") > seg.count(")"):
                starts.append(m.start())
        return min(starts) if starts else None

    def _lines(self, segment: str) -> str:
        out: list[str] = []

        def emit(text: str) -> None:
            # A space is owed after a word that ended a segment or a wrapped line; it is only written if
            # more words follow (and not before punctuation), so a held mark that vanishes leaves no gap.
            if self._owed_space and text and not self._ends_nl and text[0] not in "\n .,;:!?)":
                out.append(" ")
            self._owed_space = False
            out.append(text)
            if text:
                self._ends_nl = text.endswith("\n")
                if text.strip():
                    self._line_text = True

        pieces = segment.split("\n")
        for idx, piece in enumerate(pieces):
            ended = idx < len(pieces) - 1             # this piece was followed by a newline
            starts_line = self._line_start
            trailing_space = False
            fence = _FENCE_ANYWHERE.search(piece)
            head = piece[:fence.start()] if fence else piece
            if starts_line:
                block = False
                if _FENCE.match(piece):
                    head = ""
                elif _TABLE_RULE.match(head) or _HR.match(head):
                    head, block = "", True
                else:
                    for pattern in (_HEADING, _BULLET, _QUOTE):
                        m = pattern.match(head)
                        if m:
                            head, block = head[m.end():], True
                            break
                    if "|" in head and head.strip().startswith("|"):
                        head = ", ".join(c.strip() for c in head.strip().strip("|").split("|") if c.strip())
                        block = True
                self._last_block = block
            text = speak_inline(head)
            if starts_line:
                text = text.lstrip(" \t")
            if ended or fence:
                text = text.rstrip(" \t")
            elif text.endswith((" ", "\t")):
                text = text.rstrip(" \t")
                trailing_space = True
            if text:
                emit(text)
            if not ended and not fence and trailing_space:
                self._owed_space = True
            if fence:
                # A code block opens here (anywhere in the line). Say so once; the code itself is not read.
                after = piece[fence.end():]
                closing = _FENCE_ANYWHERE.search(after)
                if not self._said_code:
                    self._said_code = True
                    emit(("\n" if out and not out[-1].endswith("\n") else "") + CODE_ON_SCREEN + "\n")
                self._owed_space = False
                self._line_text = False
                self._ends_nl = True
                if closing:                            # a one-line block: ```code``` then more words
                    remainder = after[closing.end():]
                    pieces[idx] = remainder
                    return "".join(out) + self._requeue(remainder, pieces[idx + 1:], ended, in_fence=False)
                self._in_fence = True
                self._line_start = True
                self._buf = ("\n".join(pieces[idx + 1:]) + self._buf) if ended else self._buf
                return "".join(out)
            if ended:
                if self._line_text:
                    if self._last_block:
                        emit("\n")                    # a heading, list item or table row ends its own sentence
                    else:
                        self._owed_space = True        # a wrapped line inside a paragraph
                elif not self._ends_nl:
                    emit("\n")                        # a blank line: a paragraph break
                self._line_text = False
                self._line_start = True
            elif piece:
                self._line_start = False
        return "".join(out)

    def _requeue(self, remainder: str, later: list[str], ended: bool, in_fence: bool) -> str:
        """Put unprocessed text back at the front of the buffer and let the drain loop handle it."""
        self._in_fence = in_fence
        self._line_start = True
        self._buf = remainder.lstrip() + (("\n" + "\n".join(later)) if ended else "") + self._buf
        return ""

    @staticmethod
    def _at_boundary(out: list[str]) -> bool:
        joined = "".join(out)
        return not joined or joined.endswith("\n")
