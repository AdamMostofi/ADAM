"""Pair building, the numpy classifiers and the cue-word relation rules."""
import numpy as np

from factreader import Phrase
from factreader.classify import PairClassifier, suppress
from factreader.pairs import candidate_pairs, features
from factreader.relations import cue_family


def fake_embed(texts):
    return np.array([[len(t), t.count(" "), 1.0] for t in texts], dtype=np.float32)


def test_candidate_pairs_skip_overlaps_and_go_both_ways():
    a, b, ab = Phrase("x", 0, 1, "word"), Phrase("y", 4, 5, "word"), Phrase("x y", 0, 5, "noun")
    pairs = candidate_pairs([a, b, ab], (0, 5))
    assert {(p.a.text, p.b.text) for p in pairs} == {("x", "y"), ("y", "x")}


def test_features_have_one_row_per_pair():
    text = "logic is useful"
    a, b = Phrase("logic", 0, 5, "word"), Phrase("useful", 9, 15, "adjective")
    x = features(candidate_pairs([a, b], (0, 15)), text, fake_embed)
    assert x.shape[0] == 2 and x.shape[1] > 9


def test_classifier_learns_a_separable_toy_problem(tmp_path):
    rng = np.random.default_rng(1)
    x = rng.normal(size=(200, 4)).astype(np.float32)
    labels = ["isa" if row[0] > 1 else ("neg" if row[1] > 1 else None) for row in x]
    clf = PairClassifier(l2=1e-3).fit(x, labels)
    p, fams = clf.predict(x)
    pos = [i for i, lab in enumerate(labels) if lab]
    assert p[pos].mean() > 0.7 and p[[i for i, lab in enumerate(labels) if not lab]].mean() < 0.5
    assert sum(fams[i] == labels[i] for i in pos) / len(pos) > 0.8
    clf.save(tmp_path / "m.npz")
    assert np.allclose(PairClassifier.load(tmp_path / "m.npz").predict(x)[0], p)


def test_suppress_keeps_best_of_overlapping():
    kept = suppress([(0.9, "a"), (0.8, "a"), (0.7, "b")], lambda u, v: u[1] == v[1])
    assert [k[0] for k in kept] == [0.9, 0.7]


def test_cue_family_rules():
    assert cue_family("is not", "Logic is not x.") == "neg"
    assert cue_family("are often phrased as", "Commands are often phrased as imperatives.") == "typ"
    assert cue_family("is a", "An argument is a thing.") == "isa"
    assert cue_family("is called", "It is called x.") == "def"
    assert cue_family("are true and", "If the premises are true and x, then y.") == "impl"
    assert cue_family("", "x y") is None
