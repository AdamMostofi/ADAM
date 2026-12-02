"""factreader: read plain text into candidate facts on a CPU, in a few MB of RAM.

A hybrid reader: cheap classical stages (tokenise, tag, find phrases, pick sentences) narrow the text down, and a
small trained classifier decides which phrase pairs are facts and of what kind. It depends on nothing from ADAM so
it can stand alone.
"""
from factreader.tokenize import Token, tokenize
from factreader.tagger import PerceptronTagger
from factreader.phrases import Phrase, phrases

__all__ = ["Token", "tokenize", "PerceptronTagger", "Phrase", "phrases"]
