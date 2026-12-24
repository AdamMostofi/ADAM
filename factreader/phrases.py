"""Candidate phrases in a tagged sentence: the things a fact can be about.

Every later stage chooses among these, so a term that is never proposed here can never be extracted. The patterns
are deliberately generous (recall first); the classifier downstream is what throws candidates away.

Each token's Penn tag is coded as one letter and spans are kept when their code string fully matches a pattern:

    D determiner/possessive   J adjective, past participle   N noun, number   G gerund (VBG)
    V other verb              P preposition, "to"            C conjunction    R adverb
    W wh-word or "that"       M modal                        X anything else (punctuation...)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from factreader.tokenize import Token

_CODE = {
    "DT": "D", "PDT": "D", "PRP$": "D", "WP$": "D",
    "JJ": "J", "JJR": "J", "JJS": "J", "VBN": "J",
    "NN": "N", "NNS": "N", "NNP": "N", "NNPS": "N", "CD": "N", "PRP": "N", "FW": "N",
    "VBG": "G",
    "VB": "V", "VBZ": "V", "VBP": "V", "VBD": "V",
    "IN": "P", "TO": "P",
    "CC": "C",
    "RB": "R", "RBR": "R", "RBS": "R", "RP": "R",
    "WDT": "W", "WP": "W", "WRB": "W",
    "MD": "M",
}
_NP = r"D*R?(?:[JNG]+C)?[JNG]*N"                 # "the final sentence", "true premises", "teeth-gnashing and hair-pulling"
_NPX = rf"{_NP}(?:(?:P|C){_NP}){{0,2}}"            # "+ of the argument", "+ or conclusion", "+ with a conclusion"
_PATTERNS = {
    "noun": re.compile(_NPX),
    "gerund": re.compile(rf"G(?:{_NPX})?(?:P{_NPX})?"),                     # "evaluating arguments", "separating X from Y"
    "verb": re.compile(rf"R?V(?:P|R)?(?:{_NPX}|G{_NPX}?)"),                  # "starts with premises", "end with a conclusion"
    "adjective": re.compile(r"R?C?R?J(?:C?R?J)?"),                         # "true or false", "neither true nor false"
    "clause": re.compile(rf"{_NPX}WM?R?V(?:R|V|J|C|P|D|N|G){{0,6}}(?<![CPD])"),  # "sentence that can be true or false"
}
_MAX_LEN = 14
_INDICATOR_WORDS = {"since", "because", "so", "if", "although", "unless", "whereas", "given"}  # tagged IN, yet terms
_QUOTED = re.compile(r"[‘“'\"]([^’”'\"]{1,120})[’”'\"]")


@dataclass(frozen=True)
class Phrase:
    text: str
    start: int
    end: int
    kind: str


def code(tags: list[str]) -> str:
    return "".join(_CODE.get(t, "X") for t in tags)


def phrases(text: str, tokens: list[Token], tags: list[str], offset: int = 0) -> list[Phrase]:
    """Candidate phrases in one sentence. `text` is the whole document; token offsets index into it.

    Besides the patterns: every single word (indicator words such as "hence" are terms too) and every quoted span.
    """
    codes = code(tags)
    out: dict[tuple[int, int], Phrase] = {}

    def keep(a: int, b: int, kind: str) -> None:
        key = (a, b)
        if key not in out:
            out[key] = Phrase(text[a:b], a, b, kind)

    for i, tok in enumerate(tokens):
        if codes[i] in "NJRGV" or (codes[i] == "P" and tok.text.lower() in _INDICATOR_WORDS):
            keep(tok.start, tok.end, "word")
        for j in range(i + 2, min(len(tokens), i + _MAX_LEN) + 1):
            span = codes[i:j]
            for kind, pat in _PATTERNS.items():
                if pat.fullmatch(span):
                    keep(tokens[i].start, tokens[j - 1].end, kind)
                    break
    if tokens:
        lo, hi = tokens[0].start, tokens[-1].end
        for m in _QUOTED.finditer(text, lo, hi):
            keep(m.start(), m.end(), "quoted")
            keep(m.start(1), m.end(1), "quoted")
    return sorted(out.values(), key=lambda p: (p.start, p.end))
