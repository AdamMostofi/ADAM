"""Train factreader's pair classifier on the primer's training half and score it (Stage 5.1, #38).

Sentence embeddings come from ADAM's MiniLM (int8 ONNX, already installed). Scores use the same harness as the
other readers: the primer's held-out half (34 sentences it never trained on) and, given --geb, the GEB excerpt.
GEB results are printed as numbers only.

    python scripts/reader_eval/classic.py [--geb GEB_GOLD.json] [--out RUN_DIR]
"""
from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import family, load_gold, overlaps, restrict, score, sentences, token_f1  # noqa: E402
from factreader import PerceptronTagger, phrases, tokenize  # noqa: E402
from factreader.classify import FAMILY_PREDICATE, PairClassifier, suppress  # noqa: E402
from factreader.pairs import candidate_pairs, features  # noqa: E402
from factreader.relations import cue_family  # noqa: E402

PRIMER = ROOT / "tests/data/reader/gold-forallx-ch1.json"
REVIEW_SECONDS = 6.35
MAX_PER_SENTENCE = 3
NEG_PER_SENTENCE = 60
rng = np.random.default_rng(0)


class Doc:
    """A text cut into sentences, with every sentence's candidate pairs; features are computed one sentence at a
    time and cached as float16 (the pair rows dominate memory)."""

    def __init__(self, gold_path, tagger, embed, cache=True):
        self.cache = cache
        self.gold, self.text = load_gold(gold_path)
        self.spans = sentences(self.text)
        self.embed = embed
        self.pairs = []
        for a, b in self.spans:
            toks = tokenize(self.text[a:b], a)
            cands = phrases(self.text, toks, tagger.tag([t.text for t in toks]))
            self.pairs.append(candidate_pairs(cands, (a, b)))
        self._x = {}

    def feats(self, i):
        if not self.pairs[i]:
            return None
        if not self.cache:
            return features(self.pairs[i], self.text, self.embed, batch=64)
        if i not in self._x:
            self._x[i] = features(self.pairs[i], self.text, self.embed, batch=64).astype(np.float16)
        return self._x[i].astype(np.float32)

    class _X:
        def __init__(self, doc):
            self.doc = doc

        def __getitem__(self, i):
            return self.doc.feats(i)

    @property
    def x(self):
        return Doc._X(self)

    def labels(self, i):
        a, b = self.spans[i]
        golds = [f for f in self.gold["facts"] if overlaps(f["start"], f["end"], a, b)]
        out = []
        for p in self.pairs[i]:
            lab = None
            for f in golds:
                if token_f1(p.a.text, f["subject"]) >= 0.5 and token_f1(p.b.text, f["object"]) >= 0.5:
                    lab = family(f["predicate"]) or "other"
                    break
            out.append(lab)
        return out


def training_rows(doc, idx):
    xs, ys = [], []
    for i in idx:
        if doc.x[i] is None:
            continue
        labs = doc.labels(i)
        pos = [k for k, lab in enumerate(labs) if lab is not None]
        neg = [k for k, lab in enumerate(labs) if lab is None]
        neg = list(rng.choice(neg, size=min(len(neg), NEG_PER_SENTENCE), replace=False)) if neg else []
        keep = pos + neg
        xs.append(doc.x[i][keep])
        ys += [labs[k] for k in keep]
    return np.vstack(xs), ys


def predict(doc, idx, clf, threshold, cues=False):
    preds = []
    for i in idx:
        if doc.x[i] is None:
            continue
        p_fact, fams = clf.predict(doc.x[i])
        items = [(p, pair, fam, None) for p, pair, fam in zip(p_fact, doc.pairs[i], fams) if p >= threshold]

        def clash(u, v):
            return (overlaps(u[1].a.start, u[1].a.end, v[1].a.start, v[1].a.end)
                    and overlaps(u[1].b.start, u[1].b.end, v[1].b.start, v[1].b.end))

        for p, pair, fam, _ in suppress(items, clash)[:MAX_PER_SENTENCE]:
            a, b = doc.spans[i]
            if cues:
                fam = cue_family(pair.between(doc.text), doc.text[a:b]) or fam
            preds.append({"subject": pair.a.text, "predicate": FAMILY_PREDICATE[fam], "object": pair.b.text,
                          "start": a, "end": b, "confidence": round(float(p), 3)})
    return preds


def pick_threshold(doc, idx, l2):
    """Threshold with the best F1 on the training half, by 5-fold cross-validation over its sentences."""
    folds = [idx[k::5] for k in range(5)]
    grid = [0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.98]
    oof = {t: [] for t in grid}
    for k in range(5):
        tr = [i for f in folds[:k] + folds[k + 1:] for i in f]
        x, y = training_rows(doc, tr)
        if not any(lab is not None for lab in y):
            continue
        clf = PairClassifier(l2=l2).fit(x, y)
        for t in grid:
            oof[t] += predict(doc, folds[k], clf, t)
    keep = [doc.spans[i] for i in idx]
    gold = restrict(doc.gold, keep)
    f1 = {t: score(oof[t], gold, REVIEW_SECONDS)["f1"] for t in grid}
    return max(grid, key=lambda t: (f1[t], t)), f1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--geb")
    ap.add_argument("--out")
    ap.add_argument("--l2", type=float, default=1e-2)
    args = ap.parse_args()

    from memory.semantic_index import MiniLMEncoder
    enc = MiniLMEncoder()
    tagger = PerceptronTagger()

    t0 = time.perf_counter()
    primer = Doc(PRIMER, tagger, enc.embed)
    t_feat = time.perf_counter() - t0
    split = {tuple(s) for s in json.loads((Path.home() / ".adam-data/reader/train/split.json").read_text())["train"]}
    train = [i for i, s in enumerate(primer.spans) if s in split]
    test = [i for i, s in enumerate(primer.spans) if s not in split]

    threshold, cv = pick_threshold(primer, train, args.l2)
    x, y = training_rows(primer, train)
    t1 = time.perf_counter()
    clf = PairClassifier(l2=args.l2).fit(x, y)
    t_train = time.perf_counter() - t1
    print(json.dumps({"train_rows": len(y), "train_facts": sum(v is not None for v in y),
                      "threshold": threshold, "cv_f1": cv, "train_seconds": round(t_train, 2)}))

    results = {}
    preds = predict(primer, test, clf, threshold)
    test_gold = restrict(primer.gold, [primer.spans[i] for i in test])
    results["primer_test"] = score(preds, test_gold, REVIEW_SECONDS)
    preds_cue = predict(primer, test, clf, threshold, cues=True)
    results["primer_test_cues"] = score(preds_cue, test_gold, REVIEW_SECONDS)
    pages = sum(b - a for a, b in (primer.spans[i] for i in range(len(primer.spans)))) / 2000
    results["seconds_per_page_features"] = round(t_feat / pages, 3)
    if args.geb:
        geb = Doc(args.geb, tagger, enc.embed, cache=False)
        all_train = PairClassifier(l2=args.l2).fit(*training_rows(primer, list(range(len(primer.spans)))))
        geb_preds = predict(geb, list(range(len(geb.spans))), all_train, threshold)
        results["geb"] = score(geb_preds, geb.gold, REVIEW_SECONDS)
        results["geb_cues"] = score(predict(geb, list(range(len(geb.spans))), all_train, threshold, cues=True),
                                     geb.gold, REVIEW_SECONDS)
    results["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    print(json.dumps(results, indent=1))
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "classic-primer-test.json").write_text(json.dumps({"reader": "classic", "predictions": preds},
                                                                 ensure_ascii=False, indent=1))
        clf.save(out / "classic-model.npz")
        print("primer test predictions:")
        for p in preds_cue:
            print(f"  {p['confidence']:.2f}  {p['subject']!r} —{p['predicate']}→ {p['object']!r}")


if __name__ == "__main__":
    main()
