# factreader

Reads plain text into candidate facts (subject, relation, object) on a CPU.

It **chooses** instead of generating. Cheap classical stages find the phrases in a sentence and pair them, then a
small trained model decides which pairs are facts and of what kind. It can't invent a term that isn't in the text,
though it can still pick the wrong pair.

**Status: experimental.** The pipeline runs end to end, but its scores are too low to use (see
[Results](#results)). It's built inside ADAM and imports nothing from ADAM, so it can move to its own repository
once it works.

## Stages

| Stage | File | What it does | Status |
|---|---|---|---|
| Tokenise | `tokenize.py` | Penn-style tokens, keeping character offsets | done |
| Tag | `tagger.py` | part-of-speech tags from an averaged perceptron, using NLTK's weights | done |
| Phrases | `phrases.py` | candidate terms: noun phrases, gerunds, verb phrases, adjectives, clauses, quotes, single words | done |
| Pairs | `pairs.py`, `embed.py` | ordered phrase pairs, described by MiniLM embeddings and hand-made features | done |
| Judge A: classifier | `classify.py`, `relations.py` | logistic regression in numpy; the relation comes from cue words or a second classifier | works, scores too low |
| Judge B: tiny encoder | `encoder.py` | BERT-mini (11M parameters) reads the whole sentence with both terms marked, `@ term @` and `# term #` | code ready, not scored yet |

The two judges are alternatives. The classifier sees a summary of each pair; the encoder reads the sentence itself,
which is why it's the next thing to try.

Each pair is judged "no fact" or one of eight relation families: `isa`, `is`, `neg`, `def`, `impl`, `typ`, `part`,
`other`.

## What it needs

- **To read:** Python 3.10+, `numpy`, `onnxruntime`, `tokenizers`, and `huggingface_hub` for the first MiniLM
  download (about 23 MB). There's no PyTorch and no NLTK.
- **The tagger's data:** NLTK's `averaged_perceptron_tagger_eng` (MIT licence, a 1.5 MB zip, SHA-256 `6025f530…`),
  unzipped to `~/.cache/factreader/averaged_perceptron_tagger_eng/`, or to the folder set in
  `FACTREADER_TAGGER_DIR`.
- **A trained model.** None is included in the repository yet.

## Training

Training runs on Google Colab's free tier, using public text only. Open a notebook in Colab and choose
**Runtime → Run all**; the last cell downloads the model as a zip.

| Notebook | Trains | Runtime |
|---|---|---|
| [`factreader_encoder.ipynb`](../colab/factreader_encoder.ipynb) | the tiny encoder; exports int8 ONNX | T4 GPU |
| [`factreader_train.ipynb`](../colab/factreader_train.ipynb) | the classifier | CPU |

To score an encoder on your own machine, from ADAM's root:

```bash
python scripts/reader_eval/classic.py --encoder MODEL_DIR
```

`MODEL_DIR` holds `model.onnx`, `tokenizer.json` and `labels.json`. Add `--geb GOLD.json` to score a private gold
set as well: it prints numbers only.

### Training data and licences

| Data | Licence | Used by |
|---|---|---|
| forall x, chapter 1, training half | CC BY 4.0 | both |
| [DEFT](https://github.com/adobe-research/deft_corpus) (textbook definitions) | CC BY-NC-SA 4.0, **non-commercial** | both |
| [FewRel](https://github.com/thunlp/FewRel) (Wikipedia relations) | MIT | both |
| [DocRED](https://github.com/thunlp/DocRED) (relations across sentences) | MIT | encoder |

A model trained on DEFT has to keep DEFT's terms if it's published. The alternative is to retrain without it.

## Results

The scores are against facts the owner approved, in text the model never trained on. A guess counts when its subject
and object each overlap the approved ones by at least half (token F1 ≥ 0.5) and the relation is compatible.

| Judge | Trained on | Test set | Guesses | Correct | Precision | Recall | F1 | F1, ignoring the relation |
|---|---|---|---|---|---|---|---|---|
| Baseline: spaCy rules, 2026-12-01 | nothing | forall x, held-out half (27 facts) | 22 | 4 | 0.18 | 0.15 | 0.16 | 0.20 |
| | | GEB excerpt (27 facts) | 34 | 0 | 0.00 | 0.00 | 0.00 | 0.07 |
| Classifier, 2026-12-02 | forall x only | forall x, held-out half (27 facts) | 21 | 3 | 0.14 | 0.11 | 0.13 | 0.29 |
| | | GEB excerpt (27 facts) | 60 | 0 | 0.00 | 0.00 | 0.00 | 0.07 |
| Classifier, 2026-12-07 | plus DEFT and FewRel | forall x, held-out half | 57 | 3 | 0.05 | 0.11 | 0.07 | 0.14 |
| | | GEB excerpt | 140 | 4 | 0.03 | 0.15 | 0.05 | 0.08 |
| Tiny encoder | plus DocRED | both | | | | | not scored yet | |

- **More data didn't fix the classifier.** The public datasets outweighed the textbook's examples and pushed most
  guesses towards "defined as". For the encoder, each dataset is capped and the approved facts weigh 50 times more.
- **These test sets are small.** With 27 facts each, one fact moves recall by about 4 points.
- **Raw numbers:** [2026-12-01](../docs/measurements/2026-12-01-reader-comparison.json),
  [2026-12-02](../docs/measurements/2026-12-02-factreader-classic.json) and
  [2026-12-07](../docs/measurements/2026-12-07-factreader-colab.json).

### The ceiling

A fact can only be found if both of its terms are among the candidate phrases:

| Gold set | Cited sentence only | Plus one neighbouring sentence |
|---|---|---|
| forall x, chapter 1 (53 facts) | 36 (68%) | 50 (94%) |
| GEB, chapter 1 excerpt (27 facts) | 16 (59%) | 20 (74%) |

factreader reads one sentence at a time today, so the first column is its limit.

### Speed and memory

- **Finding phrases:** about 0.013 s a page and 60 MB of RAM, including Python.
- **Preparing pairs for the classifier:** about 0.03 s a page. The small language models tested earlier took 28–90 s.
- **Peak memory:** 468 MB for the 2026-12-02 run, which trained and scored in one process. Reading alone hasn't been
  measured with either judge.

## What's next

The [plan](../docs/research/2026-12-07-reader-data-and-passes.md) has the details. **None of this is built yet:**
1. **Score the encoder** on both gold sets.
2. **Trust scores**, so that only contradictions and a small sample per book need a person.
3. **Several reading passes:** the sentence, its context, the whole book, the author's own phrasing, and reasoning
   over the facts found, repeated until nothing new turns up.
4. **Learning from each book**, by training on facts that at least two passes agree on.
5. **Wider training data**, including programming docs, philosophy and psychology.

## Tests

From ADAM's root:

```bash
python -m pytest factreader/tests
```

These aren't part of ADAM's CI yet.
