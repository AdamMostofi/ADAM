"""The encoder's input marking (the part shared by training and reading)."""
from factreader import Phrase
from factreader.encoder import LABELS, mark, mark_pair
from factreader.pairs import Pair


def test_mark_wraps_both_terms_in_either_order():
    s = "An argument is a collection of premises."
    assert mark(s, (3, 11), (17, 39)) == "An @ argument @ is a # collection of premises #."
    assert mark(s, (17, 39), (3, 11)) == "An # argument # is a @ collection of premises @."


def test_mark_pair_uses_only_the_pairs_sentence():
    text = "Intro. An argument is valid."
    a, b = Phrase("argument", 10, 18, "noun"), Phrase("valid", 22, 27, "adjective")
    assert mark_pair(text, Pair(a, b, (7, 28))) == "An @ argument @ is # valid #."


def test_labels_start_with_none():
    assert LABELS[0] == "none" and len(set(LABELS)) == len(LABELS)
