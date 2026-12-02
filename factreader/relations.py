"""Relation family from cue words: transparent rules, tried before the learned relation classifier.

Looks at the words between the two terms, and at the start of the sentence for rules ("if ... then"). Returns
None when no cue fires, so the classifier decides.
"""
from __future__ import annotations

import re

_W = re.compile(r"[a-z’']+")
NEG = {"not", "never", "neither", "nor", "no", "n't", "cannot", "isn’t", "aren’t", "isn't", "aren't"}
TYPICAL = {"often", "usually", "generally", "typically", "many", "most", "sometimes", "normally", "tend"}
DEFINE = {"define", "defined", "defines", "means", "mean", "meaning", "called", "call", "calls", "termed", "known",
          "denotes", "read"}
PART = {"contains", "contain", "consists", "consist", "includes", "include", "has", "have", "collection", "made"}
COPULA = {"is", "are", "was", "were", "be", "count", "counts"}


def cue_family(between: str, sentence: str) -> str | None:
    words = _W.findall(between.lower())
    w = set(words)
    head = _W.findall(sentence.lower())[:3]
    if "if" in head or ("if" in w and "then" in w):
        return "impl"
    if w & NEG:
        return "neg"
    if w & TYPICAL:
        return "typ"
    if w & DEFINE:
        return "def"
    if w & PART and not (w & COPULA):
        return "part"
    if w & COPULA:
        if any(x in w for x in ("a", "an", "kind", "sort", "type", "example", "instance")):
            return "isa"
        return "is"
    return None
