"""Two small classifiers over pair features, in plain numpy.

1. **Is it a fact?** Binary logistic regression, with the classes weighted so the rare "fact" pairs count as much
   as the many "no fact" ones.
2. **Which relation?** Multinomial logistic regression over relation families, trained on fact pairs only.

Both are L2-regularised and trained by full-batch gradient descent: a few thousand rows, seconds on a CPU.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FAMILY_PREDICATE = {"isa": "subclass_of", "is": "is", "neg": "not_is", "def": "defined_as", "impl": "implies",
                    "typ": "typically", "part": "has_part", "other": "related_to"}


def _standardise(x: np.ndarray, mean=None, std=None):
    x = np.asarray(x, dtype=np.float32)
    if mean is None:
        mean, std = x.mean(axis=0), x.std(axis=0) + np.float32(1e-6)
    return ((x - mean) / std).astype(np.float32), mean.astype(np.float32), std.astype(np.float32)


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def train_logreg(x: np.ndarray, y: np.ndarray, classes: int, l2: float, steps: int = 400, lr: float = 0.5,
                 balanced: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Weights (d, k) and bias (k,) for labels y in [0, classes)."""
    x = np.ascontiguousarray(x, dtype=np.float32)    # float32 throughout: half the memory, and BLAS stays fast
    n, d = x.shape
    w = np.zeros((d, classes), dtype=np.float32)
    b = np.zeros(classes, dtype=np.float32)
    onehot = np.eye(classes, dtype=np.float32)[y]
    counts = np.bincount(y, minlength=classes).astype(np.float32)
    weight = (n / (classes * np.maximum(counts, 1)))[y] if balanced else np.ones(n, dtype=np.float32)
    weight = (weight / weight.sum()).astype(np.float32)
    for _ in range(steps):
        p = _softmax(x @ w + b)
        g = (p - onehot) * weight[:, None]
        w -= lr * (x.T @ g + l2 * w)
        b -= lr * g.sum(axis=0)
    return w, b


@dataclass
class PairClassifier:
    families: list[str] = field(default_factory=lambda: list(FAMILY_PREDICATE))
    l2: float = 1e-2
    mean: np.ndarray | None = None
    std: np.ndarray | None = None
    w_fact: np.ndarray | None = None
    b_fact: np.ndarray | None = None
    w_rel: np.ndarray | None = None
    b_rel: np.ndarray | None = None

    def fit(self, x: np.ndarray, labels: list[str | None]) -> "PairClassifier":
        """labels: a family name for a fact pair, None for no fact."""
        xs, self.mean, self.std = _standardise(x)
        is_fact = np.array([lab is not None for lab in labels], dtype=int)
        self.w_fact, self.b_fact = train_logreg(xs, is_fact, 2, self.l2)
        pos = np.flatnonzero(is_fact)
        fam = np.array([self.families.index(labels[i] if labels[i] in self.families else "other") for i in pos])
        self.w_rel, self.b_rel = train_logreg(xs[pos], fam, len(self.families), self.l2)
        return self

    def predict(self, x: np.ndarray) -> tuple[np.ndarray, list[str]]:
        """P(fact) for each row, and the most likely relation family."""
        xs, _, _ = _standardise(x, self.mean, self.std)
        p_fact = _softmax(xs @ self.w_fact + self.b_fact)[:, 1]
        fam = _softmax(xs @ self.w_rel + self.b_rel).argmax(axis=1)
        return p_fact, [self.families[i] for i in fam]

    def save(self, path: str | Path) -> None:
        np.savez_compressed(path, families=np.array(self.families), l2=self.l2, mean=self.mean, std=self.std,
                            w_fact=self.w_fact, b_fact=self.b_fact, w_rel=self.w_rel, b_rel=self.b_rel)

    @classmethod
    def load(cls, path: str | Path) -> "PairClassifier":
        z = np.load(path, allow_pickle=False)
        return cls(families=[str(f) for f in z["families"]], l2=float(z["l2"]), mean=z["mean"], std=z["std"],
                   w_fact=z["w_fact"], b_fact=z["b_fact"], w_rel=z["w_rel"], b_rel=z["b_rel"])


def suppress(items: list[tuple[float, object, object, object]], overlap) -> list:
    """Keep the best-scoring items, dropping any that `overlap` a kept one (greedy non-maximum suppression)."""
    kept = []
    for item in sorted(items, key=lambda t: -t[0]):
        if not any(overlap(item, k) for k in kept):
            kept.append(item)
    return kept
