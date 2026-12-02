# factreader

Reads plain text into candidate facts (subject, relation, object), on a CPU, in tens of MB of RAM.

It's a hybrid reader. Cheap classical stages narrow the text down, then a small trained classifier decides which
phrase pairs are facts and of what kind. It's built inside ADAM, but it imports nothing from ADAM, so it can move
to its own repository.

## Stages

| Stage | What it does | Status |
|---|---|---|
| Tokenise | Penn-style tokens, keeping character offsets | done |
| Tag | averaged-perceptron part-of-speech tagger, using NLTK's weights | done |
| Phrases | candidate terms: noun phrases, gerunds, verb phrases, adjectives, clauses, quotes, single words | done |
| Pair classifier | phrase pairs → fact or not (logistic regression on MiniLM + hand features), relation by cue rules or a second classifier | first version |
| Tiny trained encoder | a 5–23 MB encoder fine-tuned on pairs | next, needs more data |
| Learn from review | approved and rejected facts become training data | later |

## The tagger's data

The tagger needs NLTK's `averaged_perceptron_tagger_eng` (MIT licence, a 1.5 MB zip, SHA-256 `6025f530…`),
unzipped to `~/.cache/factreader/averaged_perceptron_tagger_eng/`, or to the folder set in
`FACTREADER_TAGGER_DIR`. NLTK itself isn't needed.

## Measurements

Stage 5.1 measured how many approved facts have both terms among the candidate phrases. This is the ceiling on
recall:

| Gold set | Cited sentence only | Plus one neighbouring sentence |
|---|---|---|
| forall x, ch. 1 (53 facts) | 36 (68%) | 50 (94%) |
| GEB, ch. 1 excerpt (27 facts) | 16 (59%) | 20 (74%) |

The phrase stage gives about 26–29 candidates per sentence, takes about 0.013 s per page, and peaks at 60 MB of
RAM, including Python itself.

### The first pair classifier (2026-12-02)

It was trained on the primer's training half: 35 sentences, about 25 distinct facts.

| Test set | Matched (strict) | Precision | Recall | F1 | F1 ignoring the relation |
|---|---|---|---|---|---|
| forall x, held-out half (27 facts) | 3 | 0.14 | 0.11 | 0.13 | 0.29 |
| GEB excerpt (27 facts) | 0 | 0.00 | 0.00 | 0.00 | 0.07 |

- **Speed:** 0.03 s a page for features, against 28–90 s for the small language models.
- **The bottleneck is training data, not the design.** The best decision threshold scored only F1 0.16 in
  cross-validation on the training half, and cue-word relation rules scored the same as the learned relations.
