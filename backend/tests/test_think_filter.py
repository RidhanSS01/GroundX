"""Tests for ThinkTagFilter — streaming-safe <think> tag stripping."""
import pytest

from app.adapters.think_filter import ThinkTagFilter


class TestStripOnce:
    def test_no_tags_passthrough(self):
        assert ThinkTagFilter.strip_once("Hello world") == "Hello world"

    def test_simple_think_block(self):
        assert ThinkTagFilter.strip_once("<think>reasoning</think>Answer") == "Answer"

    def test_multiple_think_blocks(self):
        text = "<think>first</think>A<think>second</think>B"
        assert ThinkTagFilter.strip_once(text) == "AB"

    def test_unclosed_think_emits_nothing(self):
        f = ThinkTagFilter()
        result = f.feed("<think>reasoning that never closes")
        result += f.flush()
        assert result == ""
        assert f.reasoning_unclosed is True

    def test_leading_whitespace_after_think_trimmed(self):
        text = "<think>reasoning</think>\n\n  Answer here"
        assert ThinkTagFilter.strip_once(text) == "Answer here"

    def test_innocent_less_than_passes_through(self):
        assert ThinkTagFilter.strip_once("a < b and c < d") == "a < b and c < d"

    def test_generic_angle_bracket_passes_through(self):
        assert ThinkTagFilter.strip_once("List<int> is a type") == "List<int> is a type"

    def test_empty_input(self):
        assert ThinkTagFilter.strip_once("") == ""

    def test_think_block_only(self):
        assert ThinkTagFilter.strip_once("<think>only reasoning</think>") == ""

    def test_text_before_and_after(self):
        assert ThinkTagFilter.strip_once("Before<think>hidden</think>After") == "BeforeAfter"


class TestStreamingSplits:
    """Test tag splits at every possible boundary."""

    def _feed_chunks(self, chunks):
        f = ThinkTagFilter()
        parts = []
        for c in chunks:
            out = f.feed(c)
            if out:
                parts.append(out)
        out = f.flush()
        if out:
            parts.append(out)
        return "".join(parts), f

    def test_open_tag_split_mid(self):
        result, _ = self._feed_chunks(["<thi", "nk>reasoning</think>Answer"])
        assert result == "Answer"

    def test_close_tag_split_mid(self):
        result, _ = self._feed_chunks(["<think>reasoning</th", "ink>Answer"])
        assert result == "Answer"

    def test_open_tag_split_every_char(self):
        tag = "<think>"
        for i in range(1, len(tag)):
            chunks = [tag[:i], tag[i:] + "hidden</think>Visible"]
            result, _ = self._feed_chunks(chunks)
            assert result == "Visible", f"Failed splitting at position {i}"

    def test_close_tag_split_every_char(self):
        tag = "</think>"
        for i in range(1, len(tag)):
            chunks = ["<think>hidden" + tag[:i], tag[i:] + "Visible"]
            result, _ = self._feed_chunks(chunks)
            assert result == "Visible", f"Failed splitting at position {i}"

    def test_answer_split_across_chunks(self):
        result, _ = self._feed_chunks(["<think>r</think>Hel", "lo w", "orld"])
        assert result == "Hello world"

    def test_multiple_blocks_streamed(self):
        result, _ = self._feed_chunks([
            "<think>a</think>X",
            "<think>b</think>Y",
        ])
        assert result == "XY"

    def test_unclosed_across_chunks(self):
        result, f = self._feed_chunks(["<think>start", "more reasoning"])
        assert result == ""
        assert f.reasoning_unclosed is True

    def test_innocent_lt_in_stream(self):
        result, _ = self._feed_chunks(["a ", "< ", "b"])
        assert result == "a < b"

    def test_generic_type_in_stream(self):
        result, _ = self._feed_chunks(["List", "<int>", " works"])
        assert result == "List<int> works"

    def test_leading_newlines_after_think_trimmed_streaming(self):
        result, _ = self._feed_chunks(["<think>r</think>", "\n\n", "Answer"])
        assert result == "Answer"


class TestConfigurableTags:
    TAGS = ("think", "thought")

    def _run(self, chunks, tags=TAGS):
        f = ThinkTagFilter(tags)
        out = "".join(f.feed(c) for c in chunks) + f.flush()
        return out

    def test_thought_block_is_removed(self):
        assert self._run(["<thought>plan it</thought>Answer."]) == "Answer."

    def test_default_tags_do_not_strip_thought(self):
        assert self._run(["<thought>x</thought>Answer."], tags=("think",)) == "<thought>x</thought>Answer."

    def test_thought_split_at_every_position(self):
        text = "<thought>reasoning here</thought>The answer is 42."
        for cut in range(1, len(text)):
            assert self._run([text[:cut], text[cut:]]) == "The answer is 42.", cut

    def test_thought_one_character_at_a_time(self):
        text = "<thought>a < b and c</thought>Done <thought>more</thought>now."
        assert self._run(list(text)) == "Done now."

    def test_mixed_tags_in_one_stream(self):
        text = "<think>one</think>A <thought>two</thought>B <think>three</think>C"
        assert self._run([text]) == "A B C"
        assert self._run(list(text)) == "A B C"

    def test_other_tag_inside_a_block_is_ignored_until_its_own_close(self):
        assert self._run(["<think>a <thought> b</think>c"]) == "c"
        assert self._run(["<thought>a <think> b</thought>c"]) == "c"

    def test_less_than_passes_through(self):
        for text in ("a < b", "if x <y then", "1 << 3", "<tho", "tag <thoughts> kept", "<thinking>kept</thinking>"):
            assert self._run([text]) == text
            assert self._run(list(text)) == text

    def test_trailing_partial_tag_is_released_on_flush(self):
        f = ThinkTagFilter(self.TAGS)
        assert f.feed("answer <tho") == "answer "
        assert f.flush() == "<tho"

    def test_unclosed_block_is_dropped_and_flagged(self):
        f = ThinkTagFilter(self.TAGS)
        out = f.feed("Hello <thought>never ends") + f.flush()
        assert out == "Hello " and f.reasoning_unclosed

    def test_strip_once_takes_tags(self):
        assert ThinkTagFilter.strip_once("<thought>x</thought>ok", self.TAGS) == "ok"

    def test_tag_names_are_validated(self):
        from app.adapters.think_filter import validate_tags
        assert validate_tags(["think", "my-tag_2"]) == ["think", "my-tag_2"]
        for bad in ([], "think", ["Think"], ["a b"], ["a>"], [""], [1]):
            with pytest.raises(ValueError):
                validate_tags(bad)
