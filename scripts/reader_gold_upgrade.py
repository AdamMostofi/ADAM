"""Upgrade the Stage 5.1 gold draft to the kernel-ready format (owner's choice, 2026-11-30).

Each fact gets a kind (definition, classification, property, rule) and a predicate: one of the kernel's own where one
fits, otherwise a clearly named one. `changed` marks a fact whose meaning the upgrade changed, so it goes back to the
owner even if it was approved before. New facts (n..) come from splitting definitions into kernel-ready parts.
Usage: python3 -I upgrade_gold.py draft.json reviews.json out.json
"""
import json
import sys
from pathlib import Path

KERNEL = {"instance_of", "subclass_of", "is", "not_is", "not_instance_of", "implies", "equals", "typically",
          "typically_not"}

# id: (kind, subject, predicate, object, changed?)
MAP = {
    "c01": ("property", "logic", "used_for", "evaluating_arguments", False),
    "c02": ("property", "logic", "not_concerned_with", "teeth-gnashing_and_hair-pulling", False),
    "c03": ("classification", "shouting_match", "not_subclass_of", "argument", False),
    "c04": ("classification", "shouting_match", "subclass_of", "disagreement", False),
    "c05": ("definition", "three_dots", "means", "therefore", False),
    "c06": ("property", "final_sentence_of_argument", "expresses", "conclusion", False),
    "c07": ("classification", "sentence_before_the_conclusion", "subclass_of", "premise", False),
    "c08": ("definition", "valid_argument", "defined_as", "argument_whose_conclusion_follows_from_its_premises", False),
    "c09": ("property", "logician", "interested_in", "argument", False),
    "c10": ("definition", "argument", "defined_as", "collection_of_premises_with_a_conclusion", False),
    "c11": ("property", "single_sentence", "can_contain", "complete_argument", False),
    "c12": ("property", "argument", "typically", "starts_with_premises", True),
    "c13": ("property", "argument", "typically", "ends_with_a_conclusion", True),
    "c14": ("rule", "analysing_an_argument", "first_step", "separating_the_conclusion_from_the_premises", False),
    "c15": ("classification", "so", "instance_of", "conclusion_indicator_word", False),
    "c16": ("classification", "therefore", "instance_of", "conclusion_indicator_word", False),
    "c17": ("classification", "hence", "instance_of", "conclusion_indicator_word", False),
    "c18": ("classification", "thus", "instance_of", "conclusion_indicator_word", False),
    "c19": ("classification", "accordingly", "instance_of", "conclusion_indicator_word", False),
    "c20": ("classification", "consequently", "instance_of", "conclusion_indicator_word", False),
    "c21": ("classification", "since", "instance_of", "premise_indicator_word", False),
    "c22": ("classification", "because", "instance_of", "premise_indicator_word", False),
    "c23": ("classification", "given_that", "instance_of", "premise_indicator_word", False),
    "c24": ("rule", "analysing_an_argument", "has_no_substitute_for", "a_good_nose", False),
    "c25": ("definition", "argument", "defined_as", "series_of_sentences", False),
    "c26": ("classification", "sentence_at_the_beginning_of_an_argument", "subclass_of", "premise", False),
    "c27": ("classification", "final_sentence_of_an_argument", "subclass_of", "conclusion", False),
    "c28": ("rule", "true_premises_and_good_argument", "implies", "reason_to_accept_the_conclusion", False),
    "c29": ("property", "logic", "only_interested_in", "sentence_that_can_be_true_or_false", False),
    "c30": ("definition", "sentence_in_logic", "defined_as", "sentence_that_can_be_true_or_false", False),
    "c31": ("property", "sentence_of_unknown_truth", "can_be_part_of", "argument", False),
    "c32": ("property", "sentence_that_can_be_true_or_false", "can_play_role_of", "premise_or_conclusion", False),
    "c33": ("classification", "‘Are you sleepy yet?’", "instance_of", "interrogative_sentence", False),
    "c34": ("property", "question", "is", "neither_true_nor_false", False),
    "c35": ("classification", "question", "not_subclass_of", "sentence_in_logic", False),
    "c36": ("classification", "answer", "typically", "sentence_in_logic", True),
    "c37": ("classification", "‘What is this course about?’", "not_instance_of", "sentence_in_logic", False),
    "c38": ("classification", "‘No one knows what this course is about’", "instance_of", "sentence_in_logic", False),
    "c39": ("property", "command", "often_phrased_as", "imperative", False),
    "c40": ("property", "command", "is", "neither_true_nor_false", False),
    "c41": ("property", "command", "not_always_phrased_as", "imperative", False),
    "c42": ("classification", "‘You will respect my authority’", "instance_of", "sentence_in_logic", False),
    "c43": ("classification", "‘Wake up!’", "instance_of", "imperative_sentence", False),
    "c44": ("property", "‘Ouch!’", "sometimes_called", "exclamatory_sentence", False),
    "c45": ("property", "‘Ouch!’", "is", "neither_true_nor_false", False),
    "c46": ("definition", "‘Ouch, I hurt my toe!’", "means", "‘I hurt my toe.’", False),
    "c47": ("property", "‘ouch’", "does_not_add", "anything_that_could_be_true_or_false", False),
    "c48": ("classification", "‘I am not sleepy.’", "instance_of", "sentence_in_logic", False),
}
# New facts: definitions split into kernel-ready parts. (id, kind, subject, predicate, object, quote)
NEW = [
    ("n01", "definition", "argument", "has_part", "premise", "an argument is any collection of premises, together with a conclusion"),
    ("n02", "definition", "argument", "has_part", "conclusion", "an argument is any collection of premises, together with a conclusion"),
    ("n03", "classification", "argument", "subclass_of", "series_of_sentences", "we can define an argument as a series of sentences"),
    ("n04", "property", "sentence_in_logic", "is", "true_or_false", "define a sentence as a sentence that can be true or false"),
    ("n05", "classification", "imperative_sentence", "not_subclass_of", "sentence_in_logic", "the command is neither true nor false"),
]

draft_path, reviews_path, out_path = map(Path, sys.argv[1:4])
draft = json.loads(draft_path.read_text(encoding="utf-8"))
reviews = json.loads(reviews_path.read_text(encoding="utf-8"))
text = (draft_path.parent / draft["source"]).read_text(encoding="utf-8")
facts = []
for c in draft["claims"]:
    kind, s, p, o, changed = MAP[c["id"]]
    approved = reviews.get(c["id"]) == "approved"
    status = "approved" if approved and not changed else "to_check"
    was = f"{c['subject']} — {c['relation_text'] if c['relation'] == 'other' else c['relation']} — {c['object']}"
    facts.append({"id": c["id"], "kind": kind, "subject": s, "predicate": p, "object": o, "kernel": p in KERNEL,
                  "quote": c["quote"], "start": c["start"], "end": c["end"], "status": status,
                  "was": was, "changed": changed, "previously_approved": approved})
for nid, kind, s, p, o, quote in NEW:
    at = text.find(quote)
    assert at >= 0, nid
    facts.append({"id": nid, "kind": kind, "subject": s, "predicate": p, "object": o, "kernel": p in KERNEL,
                  "quote": quote, "start": at, "end": at + len(quote), "status": "to_check", "was": None,
                  "changed": False, "previously_approved": False, "new": True})
out = {
    "source": draft["source"],
    "format": 2,
    "about": "Gold facts for Stage 5.1 (#38) in the kernel-ready format: each has a kind and a predicate (the kernel's own where one fits; `kernel` says so). Drafted by Claude from forall x: Calgary ch. 1 (CC BY 4.0); every fact needs the owner's check (DD.2). `status` is approved or to_check; `was` is the format-1 wording.",
    "kinds": ["definition", "classification", "property", "rule"],
    "kernel_predicates": sorted(KERNEL),
    "facts": facts,
    "not_claims": draft["not_claims"],
}
out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
todo = [f["id"] for f in facts if f["status"] == "to_check"]
print(len(facts), "facts;", sum(f["kernel"] for f in facts), "kernel-ready;", len(todo), "to check:", " ".join(todo))
