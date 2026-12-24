"""Turn public datasets into factreader training records (Stage 5.1, #38).

Each output line is {"text": sentence, "facts": [{"subject", "object", "family"}], "source"}; a sentence with no
facts is a negative example. Records stay in ~/.adam-data (never committed; DEFT is CC BY-NC-SA 4.0).

- DEFT (Adobe Research, textbook sentences): a Definition linked to its Term by Direct-/Indirect-Defines, or an
  Alias-Term linked by AKA  ->  term —def→ definition.
- FewRel (Tsinghua, Wikipedia sentences): P31 instance of -> isa, P527 has part -> part, P361 part of -> part
  (reversed), P460 said to be the same as -> def.
- DocRED (Tsinghua, MIT, Wikipedia documents, human-labelled): any of its 96 relations whose two entities are named
  in the same sentence. The kernel's relations map to their families (as FewRel); the rest are "other" facts
  (born in, author of, located in...).

    python scripts/reader_eval/build_training.py DATASETS_DIR OUT_DIR
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

DOCRED_KERNEL = {"P31": ("isa", False), "P279": ("isa", False), "P527": ("part", False), "P361": ("part", True),
                 "P460": ("def", False)}
FEWREL = {"P31": ("isa", False), "P527": ("part", False), "P361": ("part", True), "P460": ("def", False)}
DEFT_LINKS = {"Direct-Defines", "Indirect-Defines", "AKA"}


def deft_sentences(path: Path):
    """Yield (text, facts) for each sentence of one .deft file."""
    block = []
    for line in path.read_text(encoding="utf-8").splitlines() + [""]:
        cols = [c.strip() for c in line.split("\t")]
        if len(cols) >= 8 and cols[0]:
            block.append(cols)
            continue
        if block:
            yield _deft_sentence(block)
            block = []


def _deft_sentence(rows):
    base = int(rows[0][2])
    text = ""
    for tok, _, start, end, *_ in rows:
        start = int(start) - base
        text += " " * max(0, start - len(text)) + tok
    spans = defaultdict(list)          # tag id -> [(start, end)] in sentence offsets
    meta = {}                          # tag id -> (tag type, root id, relation)
    for tok, _, start, end, tag, tag_id, root, rel in rows:
        if tag == "O" or tag_id == "-1":
            continue
        spans[tag_id].append((int(start) - base, int(end) - base))
        meta[tag_id] = (tag[2:], root, rel)
    facts = []
    for tid, (kind, root, rel) in meta.items():
        if rel in DEFT_LINKS and root in spans:
            def_text = text[spans[tid][0][0]:spans[tid][-1][1]]
            term_text = text[spans[root][0][0]:spans[root][-1][1]]
            if rel == "AKA":
                facts.append({"subject": def_text, "object": term_text, "family": "def"})
            else:
                facts.append({"subject": term_text, "object": def_text, "family": "def"})
    return text, facts


def fewrel_records(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    for pid, (family, reverse) in FEWREL.items():
        for ex in data.get(pid, []):
            toks = ex["tokens"]
            text = " ".join(toks)
            starts, pos = [], 0
            for t in toks:
                starts.append(pos)
                pos += len(t) + 1

            def span(idx):
                a, b = idx[0][0], idx[0][-1]
                return text[starts[a]:starts[b] + len(toks[b])]

            h, t = span(ex["h"][2]), span(ex["t"][2])
            if reverse:
                h, t = t, h
            yield {"text": text, "facts": [{"subject": h, "object": t, "family": family}], "source": f"fewrel:{pid}"}


def docred_records(path: Path):
    """One record per sentence that names both entities of a labelled fact; sentences with none are negatives."""
    import gzip
    docs = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
    for doc in docs:
        sents = [" ".join(toks) for toks in doc["sents"]]
        facts = defaultdict(list)
        for lab in doc.get("labels", []):
            family, reverse = DOCRED_KERNEL.get(lab["r"], ("other", False))
            for mh in doc["vertexSet"][lab["h"]]:
                for mt in doc["vertexSet"][lab["t"]]:
                    if mh["sent_id"] != mt["sent_id"]:
                        continue
                    toks = doc["sents"][mh["sent_id"]]
                    h = " ".join(toks[mh["pos"][0]:mh["pos"][1]])
                    t = " ".join(toks[mt["pos"][0]:mt["pos"][1]])
                    if reverse:
                        h, t = t, h
                    f = {"subject": h, "object": t, "family": family, "relation": lab["r"]}
                    if f not in facts[mh["sent_id"]]:
                        facts[mh["sent_id"]].append(f)
        for i, text in enumerate(sents):
            yield {"text": text, "facts": facts.get(i, []), "source": "docred"}


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    n = defaultdict(int)
    with open(out / "deft.jsonl", "w", encoding="utf-8") as f:
        for split in ("train", "dev"):
            for p in sorted((src / "deft/data/deft_files" / split).glob("*.deft")):
                for text, facts in deft_sentences(p):
                    if len(text) < 20:
                        continue
                    f.write(json.dumps({"text": text, "facts": facts, "source": f"deft:{split}"}, ensure_ascii=False) + "\n")
                    n["deft_with_facts" if facts else "deft_without"] += 1
                    n["deft_facts"] += len(facts)
    with open(out / "fewrel.jsonl", "w", encoding="utf-8") as f:
        for name in ("train_wiki.json", "val_wiki.json"):
            for rec in fewrel_records(src / "fewrel" / name):
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n[rec["source"]] += 1
    docred = src / "docred"
    if docred.exists():
        with open(out / "docred.jsonl", "w", encoding="utf-8") as f:
            for name in ("train_annotated.json.gz", "dev.json.gz"):
                if (docred / name).exists():
                    for rec in docred_records(docred / name):
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        n["docred_with_facts" if rec["facts"] else "docred_without"] += 1
    print(json.dumps(n))


if __name__ == "__main__":
    main()
