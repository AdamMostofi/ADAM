"""Run one reader over one text, sentence by sentence, in its own process (so its memory is its own).
Writes predictions plus timing and peak RSS as JSON. Usage: run_reader.py READER TEXT.md OUT.json"""
from __future__ import annotations

import json
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import sentences  # noqa: E402
from readers import READERS  # noqa: E402

name, text_path, out_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
text = text_path.read_text(encoding="utf-8")
spans = sentences(text)
t0 = time.perf_counter()
reader = READERS[name]()
load = time.perf_counter() - t0
predictions, t1 = [], time.perf_counter()
for s, e in spans:
    for f in reader.read(text[s:e]):
        predictions.append({**f, "start": s, "end": e})
read_seconds = time.perf_counter() - t1
extra = {"server_peak_rss_mb": reader.server_peak_rss_mb()} if hasattr(reader, "server_peak_rss_mb") else {}
reader.close()
out_path.write_text(json.dumps({
    "reader": name, "text": text_path.name, "sentences": len(spans), "characters": len(text),
    "load_seconds": round(load, 2), "read_seconds": round(read_seconds, 2),
    "seconds_per_page": round(read_seconds / (len(text) / 2000), 2),
    "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1), **extra,
    "predictions": predictions}, ensure_ascii=False, indent=1), encoding="utf-8")
print(name, text_path.name, len(predictions), "facts", round(read_seconds, 1), "s")
