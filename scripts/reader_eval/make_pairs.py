"""Turn training records into marked-sentence examples for the encoder (Stage 5.1, #38).

For every sentence, factreader proposes its candidate phrase pairs exactly as it does when reading. A pair whose
two phrases match a labelled fact (token F1 >= 0.5 on both) takes that fact's relation family; the rest are "none".
Training on the reader's own candidates means the encoder learns the choice it will actually face.

Each source is capped (sentences with facts, sentences without, "none" pairs per sentence) and given a weight, so
that no dataset drowns the others. The primer's training half comes from its gold file.

    python scripts/reader_eval/make_pairs.py OUT.jsonl --primer GOLD.json \
        --source deft.jsonl:3000:500:1.0 --source fewrel.jsonl:2800:0:1.0 --source docred.jsonl:6000:1500:1.0
    (file:max sentences with facts:max without:weight)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import family, load_gold, overlaps, sentences, token_f1  # noqa: E402
from factreader import PerceptronTagger, phrases, tokenize  # noqa: E402
from factreader.encoder import mark  # noqa: E402
from factreader.pairs import candidate_pairs  # noqa: E402


def examples(text: str, facts: list[dict], tagger, rng, neg: int, max_pos: int = 6):
    toks = tokenize(text)
    pairs = candidate_pairs(phrases(text, toks, tagger.tag([t.text for t in toks])), (0, len(text)))
    # For each fact, its two best-matching candidate pairs are positives (so the encoder learns good boundaries);
    # other near-matches are left out rather than called "none"; everything else is a "none" candidate.
    best: dict[int, list[tuple[float, int]]] = {}
    near = set()
    for k, pr in enumerate(pairs):
        for j, f in enumerate(facts):
            s, o = token_f1(pr.a.text, f["subject"]), token_f1(pr.b.text, f["object"])
            if s >= 0.5 and o >= 0.5:
                best.setdefault(j, []).append((s + o, k))
                near.add(k)
    pos, chosen = [], set()
    for j, cands in best.items():
        for _, k in sorted(cands, reverse=True)[:2]:
            if k not in chosen:
                chosen.add(k)
                pos.append((pairs[k], facts[j]["family"]))
    negs = [(pr, "none") for k, pr in enumerate(pairs) if k not in near]
    pick = pos[:max_pos] + [negs[i] for i in rng.permutation(len(negs))[:neg]]
    return [(mark(text, (p.a.start, p.a.end), (p.b.start, p.b.end)), lab) for p, lab in pick], bool(pos)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--primer", help="gold file; its training half (even sentences) is added")
    ap.add_argument("--primer-weight", type=float, default=50.0)
    ap.add_argument("--source", action="append", default=[], help="file:with:without:weight")
    ap.add_argument("--neg", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    tagger = PerceptronTagger()
    stats = Counter()
    with open(args.out, "w", encoding="utf-8") as out:
        def write(rows, source, weight):
            for text, lab in rows:
                out.write(json.dumps({"text": text, "label": lab, "source": source, "weight": weight},
                                     ensure_ascii=False) + "\n")
                stats[f"{source}:{'fact' if lab != 'none' else 'none'}"] += 1

        if args.primer:
            gold, text = load_gold(args.primer)
            for a, b in sentences(text)[0::2]:
                facts = [{"subject": f["subject"], "object": f["object"], "family": family(f["predicate"]) or "other"}
                         for f in gold["facts"] if overlaps(f["start"], f["end"], a, b)]
                rows, _ = examples(text[a:b], facts, tagger, rng, args.neg)
                write(rows, "primer", args.primer_weight)
        for spec in args.source:
            path, with_n, without_n, weight = spec.rsplit(":", 3)
            recs = [json.loads(line) for line in open(path, encoding="utf-8")]
            name = Path(path).stem
            with_f = [r for r in recs if r["facts"]]
            without = [r for r in recs if not r["facts"]]
            chosen = [with_f[i] for i in rng.permutation(len(with_f))[:int(with_n)]] + \
                     [without[i] for i in rng.permutation(len(without))[:int(without_n)]]
            for r in chosen:
                rows, matched = examples(r["text"], r["facts"], tagger, rng, args.neg)
                stats[f"{name}:sentences_matched"] += matched
                write(rows, name, float(weight))
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
