"""factreader's tokeniser, phrase finder and (when its files are present) tagger."""
import os

import pytest

from factreader import PerceptronTagger, phrases, tokenize
from factreader.tagger import DEFAULT_DIR, ENV_DIR


def test_tokenize_keeps_offsets_and_splits_contractions():
    text = "We don't know if it's true."
    toks = tokenize(text)
    assert [t.text for t in toks] == ["We", "do", "n't", "know", "if", "it", "'s", "true", "."]
    assert all(text[t.start:t.end] == t.text for t in toks)


def test_tokenize_offset_shifts_positions():
    assert tokenize("a b", 10)[1].start == 12


def test_phrases_find_noun_phrase_with_of_and_clause():
    text = "A sentence that can be true or false is part of an argument."
    toks = tokenize(text)
    tags = ["DT", "NN", "WDT", "MD", "VB", "JJ", "CC", "JJ", "VBZ", "NN", "IN", "DT", "NN", "."]
    found = {p.text for p in phrases(text, toks, tags)}
    assert "part of an argument" in found
    assert "A sentence that can be true or false" in found
    assert "true or false" in found


def test_phrases_include_quoted_spans_and_single_words():
    text = "‘Ouch!’ is hence odd."
    toks = tokenize(text)
    tags = ["``", "UH", ".", "''", "VBZ", "RB", "JJ", "."]
    found = {p.text for p in phrases(text, toks, tags)}
    assert "Ouch!" in found and "hence" in found


_dir = os.environ.get(ENV_DIR) or str(DEFAULT_DIR)


@pytest.mark.skipif(not os.path.isdir(_dir), reason="tagger files not installed")
def test_tagger_tags_a_plain_sentence():
    words = ["An", "argument", "is", "valid", "."]
    assert PerceptronTagger().tag(words) == ["DT", "NN", "VBZ", "JJ", "."]
