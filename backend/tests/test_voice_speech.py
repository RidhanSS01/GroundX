"""SpeechTextFilter (markdown to speakable text) and SentenceSplitter, including constructs split across chunks."""
import random

import pytest

from app.voice.sentences import SentenceSplitter
from app.voice.speech_text import CODE_ON_SCREEN, SpeechTextFilter, speak_inline


def say(text: str) -> str:
    return SpeechTextFilter.process(text)


def chunked(text: str, size: int) -> str:
    f = SpeechTextFilter()
    return "".join(f.feed(text[i:i + size]) for i in range(0, len(text), size)) + f.flush()


class TestComplexityAndSymbols:
    @pytest.mark.parametrize("raw,spoken", [
        ("It runs in O(n log n) time.", "It runs in O of n log n time."),
        ("It is O(V·E) overall.", "It is O of V times E overall."),
        ("It is O(V*E) overall.", "It is O of V times E overall."),
        ("Worst case O(n^2).", "Worst case O of n squared."),
        ("Space is O(1).", "Space is O of one."),
        ("That is O(V + E) in total.", "That is O of V plus E in total."),
        ("Brute force is O(2^n) here.", "Brute force is O of two to the n here."),
        ("Factorial O(n!) is slow.", "Factorial O of n factorial is slow."),
        ("Bound Θ(n log n) and Ω(n).", "Bound Theta of n log n and Omega of n."),
        ("Nested O(log(n)) is fine.", "Nested O of log(n) is fine."),
        ("Arrow: a -> b gives c.", "Arrow: a to b gives c."),
        ("Check x <= y and a >= b, then p != q.", "Check x less than or equal to y and a greater than or equal to b, then p not equal to q."),
        ("It grows 5% a year, about ~10 times.", "It grows 5 percent a year, about about 10 times."),
        ("Use a * b and c + d here.", "Use a times b and c plus d here."),
        ("Snake_case names and a_b stay intact.", "Snake_case names and a_b stay intact."),
        ("It takes n² steps and n³ memory.", "It takes n squared steps and n cubed memory."),
    ])
    def test_spoken_forms(self, raw, spoken):
        assert say(raw) == spoken

    @pytest.mark.parametrize("raw,spoken", [
        ("Use it e.g. for graphs.", "Use it for example, for graphs."),
        ("Weighted ones, i.e. with costs.", "Weighted ones, that is, with costs."),
        ("Sorted vs. unsorted input.", "Sorted versus unsorted input."),
        ("Lists, sets, etc. are fine.", "Lists, sets, et cetera. are fine."),
        ("Done w/o a heap, or w/ one.", "Done without a heap, or with one."),
    ])
    def test_abbreviations(self, raw, spoken):
        assert say(raw) == spoken


class TestMarkdownAndCitations:
    def test_citations_vanish_without_leaving_a_gap(self):
        assert say("Binary search is fast [1]. It halves the range [1][2], then stops [1, 2].") == "Binary search is fast. It halves the range, then stops."

    def test_a_citation_next_to_punctuation_leaves_no_space_before_it(self):
        assert say("a worst case [1][2].") == "a worst case."
        assert say("as shown [3], and so on") == "as shown, and so on"

    def test_emphasis_and_code_marks_are_stripped_but_the_words_stay(self):
        assert say("This is **very** *quite* `useful` and __bold__ and ~~gone~~.") == "This is very quite useful and bold and gone."

    def test_links_keep_their_text_and_bare_urls_become_a_link(self):
        assert say("See [the docs](https://example.com/a?b=1) or https://foo.bar/baz now.") == "See the docs or a link now."
        assert say("Look ![diagram](https://x.y/d.png) here.") == "Look here."

    def test_html_is_dropped(self):
        assert say("Hello <b>bold</b> <img src=x onerror=alert(1)> world.") == "Hello bold world."

    def test_headings_lists_and_tables_become_separate_spoken_lines(self):
        text = "# Title\n\nIntro text.\n\n- first item\n- second item\n\n1. one\n2. two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
        spoken = say(text)
        lines = [l for l in spoken.split("\n") if l]
        assert lines == ["Title", "Intro text.", "first item", "second item", "one", "two", "A, B", "1, 2"]

    def test_a_wrapped_paragraph_is_one_run_of_text(self):
        assert say("Line one\nline two wraps\n\nNext para.") == "Line one line two wraps\nNext para."

    def test_blockquotes_lose_the_marker(self):
        assert say("> quoted words here\n") == "quoted words here\n"


class TestCodeBlocks:
    def test_the_code_is_dropped_and_the_screen_is_mentioned_once(self):
        text = "Here is code:\n\n```python\nprint('hi')\nx = 1 -> 2\n```\n\nThat prints hi.\n\n```js\nalert(1)\n```\n\nBye."
        spoken = say(text)
        assert spoken.count(CODE_ON_SCREEN) == 1
        assert "print(" not in spoken and "alert" not in spoken and "->" not in spoken and "range" not in spoken
        assert [l for l in spoken.split("\n") if l] == ["Here is code:", CODE_ON_SCREEN, "That prints hi.", "Bye."]

    def test_a_fence_in_the_middle_of_a_line_and_one_line_blocks(self):
        assert "x = 1" not in say("Use ```x = 1``` then more words here.")
        assert say("Use ```x = 1``` then more words here.").endswith("then more words here.")
        mid = say("More ```js\nalert(1)\n``` later, ok.")
        assert mid.startswith("More") and mid.endswith("later, ok.") and "alert" not in mid

    def test_an_unterminated_block_swallows_the_rest(self):
        spoken = say("Intro.\n\n```python\nprint(1)\nnever closed")
        assert "print" not in spoken and "never closed" not in spoken and CODE_ON_SCREEN in spoken

    def test_tilde_fences_work_too(self):
        assert "secret" not in say("A.\n\n~~~\nsecret\n~~~\n\nB.")


class TestChunkIndependence:
    TEXTS = [
        "Sorting is **O(n log n)** [1][2]. See [the docs](https://e.com/x) e.g. now.\n\n```py\nx=1\n```\nDone -> yes.",
        "# Heading here\n\nParagraph with `code` and a_b snake_case and 2 * 3 and x^2, n² steps [3].\n\n- item one [1]\n- item two\n\n1. first\n2. second\n\nEnd.",
        "Here is code:\n\n```python\nprint('hi')\nx = 1 -> 2\n```\n\nThat prints hi. More ```js\nalert(1)\n``` later, ok.",
        "The 0.92 threshold, vs. 0.5, is e.g. O(n^2) or O(V + E) [1, 2]. <b>bold</b> ![img](x.png) end.",
    ]

    @pytest.mark.parametrize("size", [1, 2, 3, 4, 5, 7, 11, 13, 29, 100])
    def test_any_chunking_gives_the_same_speech(self, size):
        for text in self.TEXTS:
            assert chunked(text, size) == say(text)

    def test_random_chunking_gives_the_same_speech(self):
        rng = random.Random(7)
        for text in self.TEXTS:
            for _ in range(150):
                f, out, i = SpeechTextFilter(), [], 0
                while i < len(text):
                    n = rng.randint(1, 14)
                    out.append(f.feed(text[i:i + n]))
                    i += n
                assert "".join(out) + f.flush() == say(text)

    def test_a_citation_or_complexity_split_in_the_middle_is_still_handled(self):
        f = SpeechTextFilter()
        out = f.feed("It is fast [") + f.feed("1") + f.feed("]. And O(n ") + f.feed("log n) too.") + f.flush()
        assert out == "It is fast. And O of n log n too."

    def test_text_is_released_as_soon_as_a_clause_is_complete(self):
        f = SpeechTextFilter()
        assert f.feed("Binary search is fast") == ""                   # nothing yet: no clause end
        assert f.feed(", really. ") == "Binary search is fast, really."          # the space after it is owed, not written yet
        assert f.feed("Next one") == "" and f.flush() == " Next one"


class TestSentenceSplitter:
    def test_basic_sentences(self):
        assert SentenceSplitter.split("Binary search halves the range each step. It needs a sorted array! Is that clear? Yes.") == [
            "Binary search halves the range each step.", "It needs a sorted array!", "Is that clear?", "Yes."]

    def test_decimals_abbreviations_and_initials_do_not_end_a_sentence(self):
        assert SentenceSplitter.split("The threshold is 0.92 for caches. Version 3.14 is out, e.g. for testing. Dr. Smith agrees vs. Jones.") == [
            "The threshold is 0.92 for caches.", "Version 3.14 is out, e.g. for testing.", "Dr. Smith agrees vs. Jones."]
        assert SentenceSplitter.split("J. Smith went to the U.S. in May. Then home.") == ["J. Smith went to the U.S. in May.", "Then home."]

    def test_a_period_inside_complexity_parentheses_is_not_an_end(self):
        assert SentenceSplitter.split("It costs O(n log n). Sort it first.") == ["It costs O(n log n).", "Sort it first."]
        assert SentenceSplitter.split("See (section 2. details) then go.") == ["See (section 2. details) then go."]

    def test_etc_ends_a_sentence_only_before_a_capital(self):
        assert SentenceSplitter.split("Lists, sets, etc. are fine. Next.") == ["Lists, sets, etc. are fine.", "Next."]
        assert SentenceSplitter.split("We use lists, sets, etc. Then we sort.") == ["We use lists, sets, etc.", "Then we sort."]

    def test_the_spoken_form_of_etc_follows_the_same_rule(self):
        assert SentenceSplitter.split("Lists, sets, et cetera. are fine. Next.") == ["Lists, sets, et cetera. are fine.", "Next."]
        assert SentenceSplitter.split("We use lists, et cetera. Then we sort.") == ["We use lists, et cetera.", "Then we sort."]

    def test_a_newline_is_a_hard_boundary(self):
        assert SentenceSplitter.split("One line\nSecond line\n\nThird.") == ["One line", "Second line", "Third."]

    def test_ellipsis_and_interrobang(self):
        assert SentenceSplitter.split("Wait... really?! Yes.") == ["Wait...", "really?!", "Yes."]

    def test_the_first_chunk_ends_at_a_comma_once_it_has_enough_words(self):
        text = "First, we have a fairly long opening clause here, and then the remainder of the sentence continues."
        out = SentenceSplitter.split(text, first_chunk_min_words=6)
        assert out == ["First, we have a fairly long opening clause here,", "and then the remainder of the sentence continues."]

    def test_a_short_opening_clause_is_not_cut_and_only_the_first_chunk_is_shortened(self):
        assert SentenceSplitter.split("First, we sort. Then, as it turns out, we search the list, step by step, until done.",
                                      first_chunk_min_words=6) == ["First, we sort.", "Then, as it turns out, we search the list, step by step, until done."]

    def test_a_long_run_on_is_split_at_a_comma_else_a_space(self):
        with_commas = "alpha beta gamma, " * 20
        out = SentenceSplitter.split(with_commas, force_split_chars=100)
        assert len(out) >= 3 and all(len(s) <= 110 for s in out) and all(s.endswith("gamma,") or s.endswith("gamma") for s in out)
        no_commas = SentenceSplitter.split("word " * 80, force_split_chars=100)
        assert len(no_commas) >= 3 and all(len(s) <= 100 for s in no_commas)

    def test_streaming_waits_for_the_end_of_a_sentence_and_flush_releases_the_rest(self):
        s = SentenceSplitter()
        assert s.feed("Binary search is fast") == []
        assert s.feed(".") == []                      # cannot tell yet: it might be 3.5 or e.g.
        assert s.feed(" It halves") == ["Binary search is fast."]
        assert s.flush() == ["It halves"]

    @pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 13])
    def test_chunking_does_not_change_the_sentences(self, size):
        text = "Binary search is fast, e.g. O(log n). Version 2.5 is out! Is it good? Dr. No says yes.\nA new line here, with a comma."
        s = SentenceSplitter()
        out = [x for i in range(0, len(text), size) for x in s.feed(text[i:i + size])] + s.flush()
        assert out == SentenceSplitter.split(text)

    def test_punctuation_only_fragments_are_dropped(self):
        assert SentenceSplitter.split("... \n ?! \nReal sentence.") == ["Real sentence."]

    def test_the_count_of_emitted_sentences_is_tracked(self):
        s = SentenceSplitter()
        s.feed("One. Two. ")
        assert s.emitted == 2


class TestEndToEndSpeech:
    def test_markdown_answer_to_sentences(self):
        answer = ("Bellman-Ford relaxes every edge V-1 times [1]. That makes it **O(V·E)** [1][2].\n\n"
                  "```python\nfor _ in range(V - 1):\n    pass\n```\n\n- It detects negative cycles\n- It handles negative weights\n")
        f, s = SpeechTextFilter(), SentenceSplitter()
        sentences = s.feed(f.feed(answer)) + s.feed(f.flush()) + s.flush()
        assert sentences == [
            "Bellman-Ford relaxes every edge V-1 times.", "That makes it O of V times E.", CODE_ON_SCREEN,
            "It detects negative cycles", "It handles negative weights"]

    def test_speak_inline_is_idempotent_on_plain_text(self):
        plain = "A plain sentence with nothing special."
        assert speak_inline(plain) == plain


class TestUnicodeSymbolsFromModels:
    @pytest.mark.parametrize("raw,spoken", [
        ("It makes V − 1 passes.", "It makes V minus 1 passes."),
        ("Bellman‑Ford handles it.", "Bellman-Ford handles it."),
        ("It works by relaxing edges – it goes through all of them.", "It works by relaxing edges, it goes through all of them."),
        ("A pause — like this one.", "A pause, like this one."),
        ("Pages 1–5 cover it.", "Pages 1 to 5 cover it."),
        ("About ≈ 10 items, or ∞ many.", "About about 10 items, or infinity many."),
        ("A value of ±3 is fine…", "A value of plus or minus 3 is fine..."),
        ("The temperature is −5 today.", "The temperature is minus 5 today."),
    ])
    def test_symbols_are_spoken(self, raw, spoken):
        assert say(raw) == spoken

    def test_a_dash_that_becomes_a_comma_gives_the_first_chunk_an_early_boundary(self):
        text = "Bellman‑Ford works by relaxing every edge repeatedly – it goes through all E edges V − 1 times, so each pass helps."
        out = SentenceSplitter.split(say(text), first_chunk_min_words=6, first_chunk_max_words=10)
        assert out[0] == "Bellman-Ford works by relaxing every edge repeatedly,"


class TestFirstChunkLimits:
    def test_a_long_opening_with_no_comma_is_cut_at_the_word_limit(self):
        text = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen and done."
        out = SentenceSplitter.split(text, first_chunk_min_words=6, first_chunk_max_words=10)
        assert out[0] == "one two three four five six seven eight nine ten" and out[1].startswith("eleven twelve")
        assert len(out) == 2                                # only the FIRST chunk is shortened

    def test_a_semicolon_or_colon_can_end_the_first_chunk_too(self):
        assert SentenceSplitter.split("There are two cases to consider here: sorted and unsorted input.", first_chunk_min_words=6)[0] == "There are two cases to consider here:"
        assert SentenceSplitter.split("It scans every element one at a time; then it stops early on a match.", first_chunk_min_words=6)[0] == "It scans every element one at a time;"

    def test_a_short_sentence_is_untouched_by_the_word_limit(self):
        assert SentenceSplitter.split("Binary search halves the range.", first_chunk_min_words=6, first_chunk_max_words=10) == ["Binary search halves the range."]

    def test_the_maximum_cannot_be_below_the_minimum(self):
        assert SentenceSplitter(first_chunk_min_words=8, first_chunk_max_words=3).first_chunk_max_words == 8

    def test_streaming_cut_matches_the_all_at_once_result(self):
        text = "one two three four five six seven eight nine ten eleven twelve thirteen. Next sentence here."
        s = SentenceSplitter(first_chunk_min_words=6, first_chunk_max_words=10)
        out = [x for i in range(0, len(text), 7) for x in s.feed(text[i:i + 7])] + s.flush()
        assert out == SentenceSplitter.split(text, first_chunk_min_words=6, first_chunk_max_words=10)
