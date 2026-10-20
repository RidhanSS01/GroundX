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
