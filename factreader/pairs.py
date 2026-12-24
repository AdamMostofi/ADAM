"""Candidate facts: ordered pairs of phrases in one sentence, each turned into a feature vector.

A pair (a, b) proposes "a — some relation — b". Its features are:

- the meaning of a, of b, and of the words between them (sentence embeddings from any `embed` function, so the
  package doesn't depend on a particular model);
- hand-made features: which cue words sit between them ("is", "not", "if", "called"...), word order, distance,
  what kind of phrase each is, and where they sit in the sentence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

import numpy as np

from factreader.phrases import Phrase

Embed = Callable[[list[str]], np.ndarray]

CUES = ["is", "are", "was", "were", "be", "not", "no", "never", "neither", "nor", "if", "then", "called", "call",
        "mean", "means", "meaning", "define", "defined", "as", "often", "usually", "generally", "typically", "many",
        "some", "all", "every", "any", "can", "cannot", "will", "of", "or", "and", "like", "such", "kind", "sort",
        "count", "same", "but", "because", "so", "therefore", "with", "in", "a", "an", "the"]
PUNCT = [",", "—", ":", ";", "(", "‘", "’", "?", "!"]
KINDS = ["word", "noun", "gerund", "verb", "adjective", "clause", "quoted"]
PRONOUNS = {"it", "they", "this", "that", "these", "those", "he", "she", "we", "you", "i", "them", "its", "their"}
_WORD = re.compile(r"[A-Za-z]+|[^\sA-Za-z]")


@dataclass(frozen=True)
class Pair:
    a: Phrase
    b: Phrase
    sentence: tuple[int, int]

    def between(self, text: str) -> str:
        lo, hi = (self.a.end, self.b.start) if self.a.end <= self.b.start else (self.b.end, self.a.start)
        return text[lo:hi].strip()


def candidate_pairs(cands: list[Phrase], sentence: tuple[int, int], max_gap_chars: int = 200) -> list[Pair]:
    """Ordered pairs of non-overlapping phrases, both directions, no more than `max_gap_chars` apart."""
    out = []
    for a in cands:
        for b in cands:
            if a.start < b.end and b.start < a.end:
                continue
            gap = b.start - a.end if a.end <= b.start else a.start - b.end
            if gap <= max_gap_chars:
                out.append(Pair(a, b, sentence))
    return out


def _hand(pair: Pair, text: str) -> np.ndarray:
    between = [w.lower() for w in _WORD.findall(pair.between(text))]
    bset = set(between)
    s0, s1 = pair.sentence
    span = max(1, s1 - s0)
    a, b = pair.a, pair.b
    f = [w in bset for w in CUES] + [p in bset for p in PUNCT]
    f += [a.kind == k for k in KINDS] + [b.kind == k for k in KINDS]
    f += [
        a.start < b.start,                                  # a comes first
        min(len(between), 30) / 30,                         # words between, scaled
        len(between) == 0,
        (a.start - s0) / span < 0.05,                       # a opens the sentence
        (s1 - b.end) / span < 0.05,                         # b closes the sentence
        a.text.lower() in PRONOUNS, b.text.lower() in PRONOUNS,
        min(len(a.text.split()), 10) / 10, min(len(b.text.split()), 10) / 10,
    ]
    return np.asarray(f, dtype=np.float32)


def features(pairs: list[Pair], text: str, embed: Embed, batch: int = 256) -> np.ndarray:
    """One row per pair: [embedding of a, of b, of the words between, hand features]."""
    if not pairs:
        return np.zeros((0, 0), dtype=np.float32)
    strings = sorted({p.a.text for p in pairs} | {p.b.text for p in pairs} | {p.between(text) or "∅" for p in pairs})
    vecs: dict[str, np.ndarray] = {}
    for i in range(0, len(strings), batch):
        chunk = strings[i:i + batch]
        for s, v in zip(chunk, embed(chunk)):
            vecs[s] = v
    rows = [np.concatenate([vecs[p.a.text], vecs[p.b.text], vecs[p.between(text) or "∅"], _hand(p, text)])
            for p in pairs]
    return np.vstack(rows).astype(np.float32)
