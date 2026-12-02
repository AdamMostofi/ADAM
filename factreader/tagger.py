"""Part-of-speech tagging with an averaged perceptron (Honnibal's design, as in TextBlob and NLTK).

The weights are NLTK's `averaged_perceptron_tagger_eng` (MIT licence, about 5.7 MB unzipped, Penn Treebank tags).
The features below must match the ones those weights were trained with, so they follow NLTK's
`nltk/tag/perceptron.py` exactly. No NLTK install is needed: only the three JSON files.
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from pathlib import Path

ENV_DIR = "FACTREADER_TAGGER_DIR"
DEFAULT_DIR = Path.home() / ".cache" / "factreader" / "averaged_perceptron_tagger_eng"
_START = ["-START-", "-START2-"]
_END = ["-END-", "-END2-"]


class PerceptronTagger:
    def __init__(self, model_dir: str | os.PathLike | None = None):
        d = Path(model_dir or os.environ.get(ENV_DIR) or DEFAULT_DIR)
        stem = "averaged_perceptron_tagger_eng"
        try:
            self.weights: dict[str, dict[str, float]] = json.loads((d / f"{stem}.weights.json").read_text())
            self.tagdict: dict[str, str] = json.loads((d / f"{stem}.tagdict.json").read_text())
            self.classes: list[str] = json.loads((d / f"{stem}.classes.json").read_text())
        except FileNotFoundError as e:
            raise FileNotFoundError(
                f"tagger files not found in {d}; set {ENV_DIR} or pass model_dir "
                "(get them from NLTK's averaged_perceptron_tagger_eng.zip)") from e

    @staticmethod
    def _normalize(word: str) -> str:
        if "-" in word and word[0] != "-":
            return "!HYPHEN"
        if word.isdigit() and len(word) == 4:
            return "!YEAR"
        if word and word[0].isdigit():
            return "!DIGITS"
        return word.lower()

    @staticmethod
    def _features(i: int, word: str, context: list[str], prev: str, prev2: str) -> dict[str, int]:
        feats: dict[str, int] = defaultdict(int)

        def add(name: str, *args: str) -> None:
            feats[" ".join((name,) + args)] += 1

        i += len(_START)
        add("bias")
        add("i suffix", word[-3:])
        add("i pref1", word[0] if word else "")
        add("i-1 tag", prev)
        add("i-2 tag", prev2)
        add("i tag+i-2 tag", prev, prev2)
        add("i word", context[i])
        add("i-1 tag+i word", prev, context[i])
        add("i-1 word", context[i - 1])
        add("i-1 suffix", context[i - 1][-3:])
        add("i-2 word", context[i - 2])
        add("i+1 word", context[i + 1])
        add("i+1 suffix", context[i + 1][-3:])
        add("i+2 word", context[i + 2])
        return feats

    def _predict(self, feats: dict[str, int]) -> str:
        scores: dict[str, float] = defaultdict(float)
        for feat, value in feats.items():
            if value == 0 or feat not in self.weights:
                continue
            for label, w in self.weights[feat].items():
                scores[label] += value * w
        return max(self.classes, key=lambda label: (scores[label], label))

    def tag(self, words: list[str]) -> list[str]:
        """Penn Treebank tag for each word."""
        prev, prev2 = _START
        context = _START + [self._normalize(w) for w in words] + _END
        tags = []
        for i, word in enumerate(words):
            t = self.tagdict.get(word) or self._predict(self._features(i, word, context, prev, prev2))
            tags.append(t)
            prev2, prev = prev, t
        return tags
