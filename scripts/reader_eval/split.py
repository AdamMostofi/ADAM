"""Split the primer's sentences into a training half and a test half (alternating), and write Needle's training
data from the training half: each sentence with the approved facts it states, or none (traps included).
Usage: split.py GOLD.json OUT_DIR"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import FACT_TOOL, load_gold, overlaps, sentences  # noqa: E402

gold, text = load_gold(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
spans = sentences(text)
train, test = spans[0::2], spans[1::2]
rows = []
for s, e in train:
    facts = [f for f in gold["facts"] if overlaps(f["start"], f["end"], s, e)]
    rows.append({"query": text[s:e], "tools": [FACT_TOOL],
                 "answers": [{"name": "record_fact", "arguments": {"subject": f["subject"].replace("_", " "),
                                                                    "relation": f["predicate"],
                                                                    "object": f["object"].replace("_", " ")}}
                             for f in facts]})
(out / "needle-train.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
(out / "split.json").write_text(json.dumps({"train": train, "test": test}), encoding="utf-8")
with_facts = sum(bool(r["answers"]) for r in rows)
print(f"{len(spans)} sentences: {len(train)} train ({with_facts} with facts, "
      f"{sum(len(r['answers']) for r in rows)} facts), {len(test)} test")
