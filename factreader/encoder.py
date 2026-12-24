"""The tiny trained encoder: reads a whole sentence with two candidate terms marked and says whether they form a
fact, and of which kind.

The terms are marked with punctuation that the tokenizer already knows (no new vocabulary): the first term as
`@ term @` and the second as `# term #`. Training (on Colab, with PyTorch) and reading (here, with onnxruntime
only) both build their input with `mark`, so they always see the same thing.

Labels: index 0 is "none" (no fact); the rest are relation families.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

LABELS = ["none", "isa", "is", "neg", "def", "impl", "typ", "part", "other"]
MAX_TOKENS = 96


def mark(sentence: str, a: tuple[int, int], b: tuple[int, int]) -> str:
    """The sentence with span a wrapped in @…@ and span b in #…#. Spans are offsets into `sentence`."""
    cuts = sorted([(a[0], "@ "), (a[1], " @"), (b[0], "# "), (b[1], " #")], key=lambda c: c[0], reverse=True)
    out = sentence
    for pos, tag in cuts:
        out = out[:pos] + tag + out[pos:]
    return out


def mark_pair(text: str, pair) -> str:
    """`mark` for a factreader Pair over a document `text`: just the pair's sentence, with both terms marked."""
    s0, s1 = pair.sentence
    return mark(text[s0:s1], (pair.a.start - s0, pair.a.end - s0), (pair.b.start - s0, pair.b.end - s0))


class PairEncoder:
    """Runs the exported int8 ONNX model. `model_dir` holds model.onnx, tokenizer.json and labels.json."""

    def __init__(self, model_dir: str | Path, threads: int | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        d = Path(model_dir)
        opts = ort.SessionOptions()
        opts.enable_cpu_mem_arena = False
        if threads:
            opts.intra_op_num_threads = threads
        self._session = ort.InferenceSession(str(d / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self._session.get_inputs()}
        self._tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self._tok.enable_truncation(max_length=MAX_TOKENS)
        self._tok.enable_padding(pad_id=0, pad_token="[PAD]")
        self.labels = json.loads((d / "labels.json").read_text())

    def probabilities(self, marked: list[str], batch: int = 64) -> np.ndarray:
        """One row of label probabilities per marked sentence."""
        out = []
        for i in range(0, len(marked), batch):
            enc = self._tok.encode_batch(marked[i:i + batch])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feeds = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            logits = self._session.run(None, {k: v for k, v in feeds.items() if k in self._inputs})[0]
            z = logits - logits.max(axis=1, keepdims=True)
            e = np.exp(z)
            out.append(e / e.sum(axis=1, keepdims=True))
        return np.vstack(out) if out else np.zeros((0, len(self.labels)), dtype=np.float32)

    def predict(self, pairs, text: str) -> tuple[np.ndarray, list[str]]:
        """P(fact) and the most likely relation family for each pair, like PairClassifier.predict."""
        p = self.probabilities([mark_pair(text, pr) for pr in pairs])
        if not len(p):
            return np.zeros(0), []
        none = self.labels.index("none")
        p_fact = 1.0 - p[:, none]
        rel = p.copy()
        rel[:, none] = -1
        return p_fact, [self.labels[i] for i in rel.argmax(axis=1)]
