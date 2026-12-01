"""Score every reader's run against the gold sets and write the comparison (JSON and a Markdown table).

Three test sets:
- primer, test half: the 34 primer sentences no reader trained on, so all four readers compare fairly;
- primer, all: every primer sentence (the trained reader saw half of it, so it's not scored here);
- GEB: the local excerpt, a hard case none of them saw.
Review minutes per accepted fact assumes the owner's careful pace from the primer's first review round.
Usage: compare.py RUNS_DIR PRIMER_GOLD GEB_GOLD SPLIT.json OUT_DIR"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import load_gold, overlaps, restrict, score  # noqa: E402

runs, primer_path, geb_path, split_path, out = (Path(a) for a in sys.argv[1:6])
primer, _ = load_gold(primer_path)
geb, _ = load_gold(geb_path)
split = json.loads(split_path.read_text())
test_half = restrict(primer, [tuple(x) for x in split["test"]])

# The owner's careful review pace: seconds between decisions in the first round, gaps over two minutes left out.
gaps = [f["review"]["seconds_since_previous_decision"] for f in primer["facts"]
        if f["review"].get("seconds_since_previous_decision") and f["review"]["at"] < "2026-11-30T14:30"]
review_seconds = statistics.median(g for g in gaps if g <= 120)

rows = []
for reader in ("rules", "needle", "needle_trained", "nuextract"):
    for text, gold in (("primer", primer), ("geb", geb)):
        f = runs / f"{reader}-{text}.json"
        if not f.exists():
            continue
        run = json.loads(f.read_text(encoding="utf-8"))
        preds = run["predictions"]
        sets = [("primer test half", test_half, [p for p in preds if any(overlaps(p["start"], p["end"], a, b) for a, b in split["test"])])] \
            if text == "primer" else [("GEB", gold, preds)]
        if text == "primer" and reader != "needle_trained":
            sets.append(("primer all", gold, preds))
        for label, g, p in sets:
            rows.append({"reader": reader, "set": label, **score(p, g, review_seconds),
                         "seconds_per_page": run["seconds_per_page"], "load_seconds": run["load_seconds"],
                         "peak_rss_mb": run.get("server_peak_rss_mb") or run["peak_rss_mb"],
                         "rss_note": "llama-server process" if run.get("server_peak_rss_mb") else "reader process"})

report = {"review_seconds_per_fact": review_seconds, "rows": rows}
out.mkdir(parents=True, exist_ok=True)
(out / "reader-comparison.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
head = ("| Reader | Set | Facts found | Precision | Recall | F1 | Loose F1 | Citation | Traps | Review min/fact | "
        "s/page | RAM MB |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
lines = [head]
for r in rows:
    lines.append(f"| {r['reader']} | {r['set']} | {r['matched']}/{r['gold']} ({r['predictions']} guesses) | "
                 f"{r['precision']:.2f} | {r['recall']:.2f} | {r['f1']:.2f} | {r['loose_f1']:.2f} | "
                 f"{r['citation_accuracy'] if r['citation_accuracy'] is not None else '–'} | {r['trap_extractions']} | "
                 f"{r['review_minutes_per_accepted_fact'] if r['review_minutes_per_accepted_fact'] is not None else '–'} | "
                 f"{r['seconds_per_page']} | {r['peak_rss_mb']} |")
(out / "reader-comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
print("review seconds per fact (median, careful round):", review_seconds)
