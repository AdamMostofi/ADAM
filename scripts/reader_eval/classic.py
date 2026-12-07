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


EXTRA: list = []          # (x, labels) from public datasets, added to every fit


def extra_rows(path, tagger, embed, max_with, max_without, neg_per_sentence, seed=0):
    """Labelled pair rows from a build_training.py JSONL file: every matched pair, plus a few unmatched ones."""
    recs = [json.loads(line) for line in open(path, encoding="utf-8")]
    r = np.random.default_rng(seed)
    with_f = [x for x in recs if x["facts"]]
    without = [x for x in recs if not x["facts"]]
    pick = [with_f[i] for i in r.permutation(len(with_f))[:max_with]] +            [without[i] for i in r.permutation(len(without))[:max_without]]
    xs, ys, matched = [], [], 0
    for rec in pick:
        text = rec["text"]
        toks = tokenize(text)
        cands = phrases(text, toks, tagger.tag([t.text for t in toks]))
        pairs = candidate_pairs(cands, (0, len(text)))
        labs = []
        for pr in pairs:
            lab = None
            for f in rec["facts"]:
                if token_f1(pr.a.text, f["subject"]) >= 0.5 and token_f1(pr.b.text, f["object"]) >= 0.5:
                    lab = f["family"]
                    break
            labs.append(lab)
        pos = [k for k, lab in enumerate(labs) if lab]
        neg = [k for k, lab in enumerate(labs) if not lab]
        matched += bool(pos)
        neg = list(r.choice(neg, size=min(len(neg), neg_per_sentence), replace=False)) if neg else []
        keep = pos[:6] + neg
        if keep:
            xs.append(features([pairs[k] for k in keep], text, embed, batch=64).astype(np.float16))
            ys += [labs[k] for k in keep]
    return np.vstack(xs), ys, matched


def fit(x, y, l2):
    for ex, ey in EXTRA:
        x, y = np.vstack([x, ex.astype(np.float32)]), list(y) + list(ey)
    return PairClassifier(l2=l2).fit(x, y)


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
        if not doc.pairs[i]:
            continue
        if hasattr(clf, "probabilities"):                      # the trained encoder reads marked sentences
            p_fact, fams = clf.predict(doc.pairs[i], doc.text)
        else:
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
        clf = fit(x, y, l2)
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
    ap.add_argument("--extra", action="append", default=[], help="build_training.py JSONL to add")
    ap.add_argument("--extra-with", type=int, default=1500)
    ap.add_argument("--extra-without", type=int, default=500)
    ap.add_argument("--extra-neg", type=int, default=8)
    ap.add_argument("--load", help="score with a model saved by an earlier --out run instead of training")
    ap.add_argument("--encoder", help="score a trained encoder folder (model.onnx, tokenizer.json, labels.json)")
    ap.add_argument("--threads", type=int, help="onnxruntime threads (default: all cores)")
    args = ap.parse_args()

    if args.encoder:
        enc = None
    else:
        from factreader.embed import MiniLM
        enc = MiniLM(threads=args.threads)
    tagger = PerceptronTagger()

    for path in ([] if (args.load or args.encoder) else args.extra):
        t = time.perf_counter()
        ex, ey, matched = extra_rows(path, tagger, enc.embed, args.extra_with, args.extra_without, args.extra_neg)
        EXTRA.append((ex, ey))
        print(json.dumps({"extra": Path(path).name, "rows": len(ey), "fact_rows": sum(v is not None for v in ey),
                          "sentences_with_a_matched_fact": matched, "seconds": round(time.perf_counter() - t)}))
    t0 = time.perf_counter()
    primer = Doc(PRIMER, tagger, enc.embed if enc else None)
    t_feat = time.perf_counter() - t0
    train = list(range(0, len(primer.spans), 2))     # the same alternating split as split.py
    test = list(range(1, len(primer.spans), 2))

    if args.encoder:
        from factreader.encoder import PairEncoder
        clf = all_train = PairEncoder(args.encoder, threads=args.threads)
        grid = [0.3, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99]
        tg = restrict(primer.gold, [primer.spans[i] for i in train])
        f1 = {t: score(predict(primer, train, clf, t), tg, REVIEW_SECONDS)["f1"] for t in grid}
        threshold = max(grid, key=lambda t: (f1[t], t))
        curve = {t: score(predict(primer, test, clf, t), restrict(primer.gold, [primer.spans[i] for i in test]),
                          REVIEW_SECONDS)["f1"] for t in grid}
        print(json.dumps({"encoder": args.encoder, "threshold_from_training_half": threshold, "train_half_f1": f1,
                          "held_out_f1_by_threshold": curve}))
    elif args.load:
        meta = json.loads((Path(args.load) / "classic-meta.json").read_text())
        threshold = meta["threshold"]
        clf = PairClassifier.load(Path(args.load) / "classic-model.npz")
        all_train = PairClassifier.load(Path(args.load) / "classic-model-all.npz")
        print(json.dumps({"loaded": args.load, "threshold": threshold}))
    else:
        threshold, cv = pick_threshold(primer, train, args.l2)
        x, y = training_rows(primer, train)
        t1 = time.perf_counter()
        clf = fit(x, y, args.l2)
        t_train = time.perf_counter() - t1
        all_train = fit(*training_rows(primer, list(range(len(primer.spans)))), args.l2)
        print(json.dumps({"train_rows": len(y) + sum(len(ey) for _, ey in EXTRA),
                          "train_facts": sum(v is not None for v in y) + sum(v is not None for _, ey in EXTRA for v in ey),
                          "threshold": threshold, "cv_f1": cv, "train_seconds": round(t_train, 2)}))

    results = {}
    preds = predict(primer, test, clf, threshold)
    test_gold = restrict(primer.gold, [primer.spans[i] for i in test])
    results["primer_test"] = score(preds, test_gold, REVIEW_SECONDS)
    preds_cue = predict(primer, test, clf, threshold, cues=True)
    results["primer_test_cues"] = score(preds_cue, test_gold, REVIEW_SECONDS)
    pages = sum(b - a for a, b in (primer.spans[i] for i in range(len(primer.spans)))) / 2000
    results["seconds_per_page_features"] = round(t_feat / pages, 3)
    if args.encoder:
        t2 = time.perf_counter()
        predict(primer, list(range(len(primer.spans))), clf, threshold)
        results["seconds_per_page_encoder"] = round((time.perf_counter() - t2) / pages, 3)
    if args.geb:
        geb = Doc(args.geb, tagger, enc.embed if enc else None, cache=False)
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
        if not args.load and not args.encoder:
            clf.save(out / "classic-model.npz")
            all_train.save(out / "classic-model-all.npz")
            (out / "classic-meta.json").write_text(json.dumps({"threshold": threshold, "extra": args.extra,
                                                               "results": results}, indent=1))
        print("primer test predictions:")
        for p in preds_cue:
            print(f"  {p['confidence']:.2f}  {p['subject']!r} —{p['predicate']}→ {p['object']!r}")


if __name__ == "__main__":
    main()
