"""Shared pieces of the Stage 5.1 reader test (#38): sentences, the fact tool, and scoring against a gold set.

**Sentences.** Every reader reads the same sentences, cut here, so a prediction cites the sentence it came from by
character offsets, and citation accuracy is comparable.

**Matching.** A predicted fact matches a gold fact when its subject and object each share at least half their words
with the gold ones (token F1 >= 0.5, after lowercasing, dropping articles and quote marks, and trimming plurals),
and, in strict mode, its relation is in the same family (kinds of "is a", definitions, negations, rules...), or
shares half its words with a gold relation outside the families. "is", "is a" and "defined as" count as one
family, because books state definitions and kinds with a plain "is" (changed after the first run showed
"argument is a collection of premises…" failing against the approved definition; both runs are reported). Loose mode ignores the relation. Each prediction
matches at most one gold fact and the reverse, best scores first.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PAGE_CHARS = 2000            # "a page" for time per page
ARTICLES = {"a", "an", "the", "every", "all", "any", "some", "this", "that", "these", "those"}
FAMILIES = {
    "isa": {"instance_of", "subclass_of", "is_a", "isa", "kind_of", "type_of", "is_an", "count_as", "counts_as"},
    "is": {"is", "are", "be", "has_property"},
    "neg": {"not_is", "not_instance_of", "not_subclass_of", "not_is_a", "is_not", "not_equals", "not"},
    "def": {"defined_as", "means", "equals", "also_called", "stands_for", "called", "is_called", "define", "definition",
            "is_defined_as", "same_as"},
    "impl": {"implies", "if_then", "then"},
    "typ": {"typically", "typically_not", "often", "usually", "generally"},
    "part": {"has_part", "has", "contains", "composed_of", "consists_of", "have"},
}
FACT_TOOL = {
    "name": "record_fact",
    "description": "Record one fact the text states, as subject, relation, object.",
    "parameters": {"type": "object", "properties": {
        "subject": {"type": "string", "description": "who or what the fact is about"},
        "relation": {"type": "string", "description": "the relation, e.g. instance_of, subclass_of, is, defined_as, implies"},
        "object": {"type": "string", "description": "the other side of the relation"},
    }, "required": ["subject", "relation", "object"]},
}


def sentences(text: str) -> list[tuple[int, int]]:
    """(start, end) of each sentence, skipping Markdown headings; text[start:end] is the sentence exactly."""
    spans = []
    for block in re.finditer(r"[^\n]+(?:\n(?!\n)[^\n]*)*", text):
        if block.group().lstrip().startswith("#"):
            continue
        b0 = block.start()
        cut = [0] + [m.end() for m in re.finditer(r"[.?!][”’\"')]?\s+(?=[A-Z‘“\"'(])", block.group())] + [len(block.group())]
        for a, b in zip(cut, cut[1:]):
            s, e = b0 + a, b0 + b
            while s < e and text[s].isspace():
                s += 1
            while e > s and text[e - 1].isspace():
                e -= 1
            if e > s:
                spans.append((s, e))
    return spans


def norm_words(term: str) -> list[str]:
    t = term.lower().replace("_", " ").replace("-", " ")
    t = re.sub(r"[‘’'\"“”`]", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    out = []
    for w in t.split():
        if w in ARTICLES:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def token_f1(a: str, b: str) -> float:
    wa, wb = norm_words(a), norm_words(b)
    if not wa or not wb:
        return 0.0
    common = sum(min(wa.count(w), wb.count(w)) for w in set(wa))
    if not common:
        return 0.0
    p, r = common / len(wa), common / len(wb)
    return 2 * p * r / (p + r)


def family(predicate: str) -> str | None:
    key = "_".join(norm_words(predicate)) or predicate.lower()
    raw = predicate.lower().strip().replace(" ", "_")
    for name, members in FAMILIES.items():
        if raw in members or key in members:
            return name
    return None


COPULAR = {"isa", "is", "def"}   # books state definitions and kinds with plain "is": these three are compatible


def relation_ok(pred: str, gold: str) -> bool:
    fp, fg = family(pred), family(gold)
    if fp in COPULAR and fg in COPULAR:
        return True
    if fp or fg:
        return fp == fg
    return token_f1(pred, gold) >= 0.5


def match(predictions: list[dict], gold: list[dict], strict: bool) -> list[tuple[int, int, float]]:
    pairs = []
    for i, p in enumerate(predictions):
        for j, g in enumerate(gold):
            s, o = token_f1(p["subject"], g["subject"]), token_f1(p["object"], g["object"])
            if s >= 0.5 and o >= 0.5 and (not strict or relation_ok(p["predicate"], g["predicate"])):
                pairs.append((i, j, (s + o) / 2))
    pairs.sort(key=lambda x: -x[2])
    used_p, used_g, out = set(), set(), []
    for i, j, sc in pairs:
        if i not in used_p and j not in used_g:
            used_p.add(i)
            used_g.add(j)
            out.append((i, j, sc))
    return out


def overlaps(a0, a1, b0, b1) -> bool:
    return a0 < b1 and b0 < a1


def score(predictions: list[dict], gold: dict, review_seconds: float) -> dict:
    """Precision, recall, citation accuracy, traps and per-kind recall of one reader on one text."""
    facts = gold["facts"]
    strict = match(predictions, facts, strict=True)
    loose = match(predictions, facts, strict=False)
    n, g = len(predictions), len(facts)

    def prf(m):
        p = len(m) / n if n else 0.0
        r = len(m) / g if g else 0.0
        return round(p, 3), round(r, 3), round(2 * p * r / (p + r), 3) if p + r else 0.0

    sp, sr, sf = prf(strict)
    lp, lr, lf = prf(loose)
    cited = sum(overlaps(predictions[i]["start"], predictions[i]["end"], facts[j]["start"], facts[j]["end"]) for i, j, _ in strict)
    matched_preds = {i for i, _, _ in loose}
    traps = sum(1 for i, p in enumerate(predictions) if i not in matched_preds and any(
        overlaps(p["start"], p["end"], t["start"], t["end"]) for t in gold.get("not_claims", []) if "start" in t))
    by_kind = {}
    for kind in sorted({f["kind"] for f in facts}):
        ids = [j for j, f in enumerate(facts) if f["kind"] == kind]
        hit = {j for _, j, _ in strict}
        by_kind[kind] = f"{sum(j in hit for j in ids)}/{len(ids)}"
    review_min = (n * review_seconds / len(strict) / 60) if strict else None
    return {"predictions": n, "gold": g, "matched": len(strict),
            "precision": sp, "recall": sr, "f1": sf,
            "loose_precision": lp, "loose_recall": lr, "loose_f1": lf,
            "citation_accuracy": round(cited / len(strict), 3) if strict else None,
            "trap_extractions": traps, "recall_by_kind": by_kind,
            "review_minutes_per_accepted_fact": round(review_min, 2) if review_min is not None else None}


def load_gold(path: str | Path) -> tuple[dict, str]:
    path = Path(path)
    gold = json.loads(path.read_text(encoding="utf-8"))
    text = (path.parent / gold["source"]).read_text(encoding="utf-8")
    return gold, text


def restrict(gold: dict, keep: list[tuple[int, int]]) -> dict:
    """The gold set limited to facts whose quote lies in the given sentences (for a held-out half)."""
    inside = lambda f: any(overlaps(f["start"], f["end"], a, b) for a, b in keep)  # noqa: E731
    return {**gold, "facts": [f for f in gold["facts"] if inside(f)],
            "not_claims": [t for t in gold.get("not_claims", []) if "start" in t and inside(t)]}
