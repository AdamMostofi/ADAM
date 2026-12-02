"""How many gold facts could the factreader possibly find? (Stage 5.1, #38)

For each approved fact, look at the candidate phrases factreader proposes in the sentence(s) its quote lies in, and
check whether some candidate matches the subject and some matches the object (token F1 >= 0.5, the same test the
reader scores use). A fact whose terms are never proposed can never be extracted, so this is a ceiling on recall.

Prints counts only, plus per-fact misses for gold sets passed with --show (never pass it for private books).

    python scripts/reader_eval/phrase_ceiling.py GOLD.json [GOLD2.json ...] [--show GOLD.json] [--window 1]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import load_gold, sentences, token_f1  # noqa: E402
from factreader import PerceptronTagger, phrases, tokenize  # noqa: E402

THRESHOLD = 0.5


def sentence_candidates(text: str, tagger: PerceptronTagger) -> tuple[list[tuple[int, int]], list[list]]:
    spans = sentences(text)
    cands = []
    for a, b in spans:
        toks = tokenize(text[a:b], a)
        tags = tagger.tag([t.text for t in toks])
        cands.append(phrases(text, toks, tags))
    return spans, cands


def best(term: str, cands) -> tuple[float, str]:
    scored = [(token_f1(term, c.text), c.text) for c in cands]
    return max(scored, default=(0.0, ""))


def run(path: str, tagger: PerceptronTagger, window: int, show: bool) -> dict:
    gold, text = load_gold(path)
    t0 = time.perf_counter()
    spans, cands = sentence_candidates(text, tagger)
    secs = time.perf_counter() - t0
    hit_s = hit_o = hit_both = 0
    misses = []
    for f in gold["facts"]:
        idx = [i for i, (a, b) in enumerate(spans) if a < f["end"] and f["start"] < b]
        if idx:
            idx = list(range(max(0, idx[0] - window), min(len(spans), idx[-1] + window + 1)))
        pool = [c for i in idx for c in cands[i]]
        s, s_txt = best(f["subject"], pool)
        o, o_txt = best(f["object"], pool)
        hit_s += s >= THRESHOLD
        hit_o += o >= THRESHOLD
        hit_both += s >= THRESHOLD and o >= THRESHOLD
        if show and not (s >= THRESHOLD and o >= THRESHOLD):
            misses.append(f"{f['id']}: subject {f['subject']!r} best {s_txt!r} ({s:.2f}); "
                          f"object {f['object']!r} best {o_txt!r} ({o:.2f})")
    n = len(gold["facts"])
    per_sentence = sum(map(len, cands)) / max(1, len(cands))
    return {"gold": Path(path).name, "facts": n, "subject_found": hit_s, "object_found": hit_o,
            "both_found": hit_both, "ceiling": round(hit_both / n, 3), "window": window,
            "sentences": len(spans), "candidates_per_sentence": round(per_sentence, 1),
            "seconds_per_page": round(secs / max(1, len(text) / 2000), 3), "misses": misses}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gold", nargs="+")
    ap.add_argument("--show", action="append", default=[], help="print per-fact misses for this gold file")
    ap.add_argument("--window", type=int, default=0, help="also search this many neighbouring sentences")
    args = ap.parse_args()
    tagger = PerceptronTagger()
    for path in args.gold:
        r = run(path, tagger, args.window, show=path in args.show)
        misses = r.pop("misses")
        print(json.dumps(r))
        for m in misses:
            print("  miss", m)


if __name__ == "__main__":
    main()
