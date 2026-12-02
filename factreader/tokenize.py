"""Split a sentence into Penn-Treebank-style tokens, keeping each token's character offsets."""
from __future__ import annotations

import re
from dataclasses import dataclass

# Order matters: quoted marks and contractions before plain words, then words, numbers, then any other symbol.
_TOKEN = re.compile(
    r"""(?x)
      n['’]t\b                      # n't  (split off "don't" -> do + n't)
    | ['’](?:s|re|ve|ll|d|m)\b      # 's 're 've 'll 'd 'm
    | [A-Za-z]+(?=n['’]t\b)         # the "do" of "don't"
    | [A-Za-z]+(?:-[A-Za-z]+)*      # words, with inner hyphens
    | \d+(?:[.,]\d+)*               # numbers
    | \.\.\.|[—–]|--                # ellipsis, dashes
    | \S                            # any other single symbol
    """
)


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


def tokenize(text: str, offset: int = 0) -> list[Token]:
    """Tokens of `text`; offsets are relative to `offset` (pass a sentence's start to get document offsets)."""
    return [Token(m.group(), offset + m.start(), offset + m.end()) for m in _TOKEN.finditer(text)]
