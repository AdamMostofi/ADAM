# A classical reader: prior art to reuse

**Status:** research note, 2026-12-01, Stage 5.1 (#38). Follows
[reading-alternatives](2026-12-01-reading-alternatives.md).

**The direction:** build a reader from classical NLP and machine learning (patterns, chunking, embeddings, kNN,
trees, clustering) that runs on a CPU with little RAM. This note collects the work to borrow from, step by step.
Every claim comes from the linked source, not from a run of ours.

## Step 0: tagging the words (replacing spaCy)

- **An averaged-perceptron part-of-speech tagger** is a well-known 200-line Python algorithm. Honnibal reports
  96.8% accuracy for the pure-Python version ([explosion.ai](https://explosion.ai/blog/part-of-speech-pos-tagger-in-python)).
  NLTK ships a trained one, about 2.5 MB zipped ([NLTK API](https://www.nltk.org/api/nltk.tag.perceptron.html)).
- The same perceptron design also chunks noun phrases when trained on CoNLL-2000. The Haskell library chatter does
  both ([chatter](https://hackage.haskell.org/package/chatter-0.9.0.0/docs/chatter.haddock)).
- **What we'd take:** the tagger, and a noun-phrase chunker built on its tags. Together they're a few MB instead of
  spaCy's 150.

## Step 1: finding sentences that hold facts

- **Word-Class Lattices** (Navigli & Velardi, ACL 2010) learn definition shapes from examples. Each cluster of
  definition sentences becomes a lattice of frequent words and parts of speech. The authors report beating hand-made
  patterns, which have low precision and recall because definitions vary so much
  ([P10-1134](https://aclanthology.org/P10-1134/)). This is essentially "clustering plus patterns", learned from
  labelled sentences.
- **Definition extraction in maths text** is treated as yes/no sentence classification, with labelled datasets:
  WFMALL ([LREC 2020](https://aclanthology.org/2020.lrec-1.256/)), Chicago and TAC
  ([arXiv 2406.13827](https://arxiv.org/abs/2406.13827v1)), and a graph-theory corpus. forall x is logic, so it's
  close to these.
- **The DEFT corpus** (SemEval-2020 Task 6) has about 21,000 labelled textbook sentences. Without BERT, TüKaPo
  scored F1 0.69 at finding definition sentences; the transformers scored 0.83
  ([TüKaPo](https://preview.aclanthology.org/setup/2020.semeval-1.95),
  [ACNLP](https://preview.aclanthology.org/setup/2020.semeval-1.58)). It's a realistic target for a classical
  classifier.
- **Conditionals:** classic pattern and rule methods key on connectives such as "if", and then parse the clause
  ([survey](https://arxiv.org/pdf/1605.07895)). CATE keeps nested if-then logic as a tree
  ([CATE](https://arxiv.org/pdf/2107.10023)), which matters for `implies` facts.

## Step 2: splitting sentences into clean propositions

- **Graphene** (Lambda-3) simplifies sentences with hand-made rules, splitting them into core and context
  clauses that are linked by rhetorical relations. Its rule set is published
  ([arXiv 1807.11276](https://arxiv.org/abs/1807.11276), [code](https://github.com/Lambda-3/Graphene)).
- **ClausIE and MinIE:** sentences are split into clauses, then facts are shortened. MinIE keeps negation ("not
  necessarily") and certainty as labels rather than dropping them, which suits `not_is` and `typically`
  ([MinIE](https://github.com/gkiril/minie)).
- **ReVerb:** relations are verb phrases matching two simple syntactic and lexical constraints
  ([survey](https://arxiv.org/pdf/1806.05599)).
- **What we'd take:** these are Java systems with heavy parsers, so we'd port their **rules**, not their code.

## Step 3: choosing the relation (the classifier)

- **SetFit**'s recipe is sentence embeddings plus a logistic-regression head. Few-shot, because K examples give
  K(K-1)/2 training pairs ([arXiv 2209.11055](https://arxiv.org/pdf/2209.11055)). That fits our 80 facts.
- **A random forest on handcrafted features** (entity tags, positions) reached F1 0.994 at DEFT's relation-labelling
  subtask ([ACNLP](https://preview.aclanthology.org/setup/2020.semeval-1.58)). That subtask is easier than ours,
  because the terms are given, but it supports the approach.
- **Balanced random forests** build each tree from equal-size samples of "fact" and "no fact", made for rare
  definitions (Degórski & Kobyliński). Our candidates will be mostly "no fact".
- **Is-a pairs:**
  - Plain Hearst patterns beat embedding methods on standard benchmarks. A low-rank (SVD) version of their counts
    fixes their sparsity ([Roller et al. 2018](https://arxiv.org/abs/1806.03191),
    [code](https://github.com/facebookresearch/hypernymysuite)).
  - Projection learning maps a word's vector toward its parent's ([Fu et al. 2014](https://aclanthology.org/P14-1113.pdf),
    [negative sampling](https://arxiv.org/abs/1707.03903)).
  - **A warning:** classifiers that are given word pairs tend to memorise words rather than learn the relation
    (Levy et al. 2015). Our features should look at the sentence's wording, not only the two words.

## Step 4: growing from few examples

- **DIPRE → Snowball → BREDS:**
  - Start from a few seed facts, find the sentences containing them, and turn the text between the two terms into
    patterns.
  - Cluster those patterns, keep the confident ones, and repeat.
  - BREDS uses word embeddings for the clustering ([BREDS](https://pypi.org/project/breds),
    [EMNLP 2015](https://preview.aclanthology.org/moar-dois/D15-1056.pdf)).
  - The known risk is drift into wrong meanings, which is controlled by confidence scores. This is exactly the
    kNN and clustering idea, and it's mature.
- **Snorkel's weak supervision:** write many rough rules ("labelling functions") that vote or abstain. A model
  learns how accurate each rule is without ground truth, and combines them ([arXiv 1711.10160](https://arxiv.org/pdf/1711.10160)).
  It turns our rules into training labels for the classifier.
- **The owner's approvals** in review are a stronger signal than any of these, so every approved or rejected fact
  feeds back in.

## Step 5: grouping concepts

- **Text2Onto** combines patterns, association statistics and hierarchical clustering to build an ontology
  ([paper](https://www.aifb.kit.edu/images/archive/2/21/20090816103033%212005_907_Cimiano_Text2Onto_-_A_F_1.pdf)).
- **OntoLearn Reloaded** turns definitions into a graph, then prunes it into a taxonomy
  ([J13-3007](https://preview.aclanthology.org/fix_video/J13-3007.pdf)).
- **Concept maps from textbooks:** the order in which concepts first appear helps reveal prerequisites
  ([Wang et al., CIKM 2016](https://clgiles.ist.psu.edu:443/pubs/CIKM2016-textbooks.pdf)).

## Embeddings

ADAM already runs all-MiniLM-L6-v2 (int8 ONNX) for memory search, so it's free to reuse. **Model2Vec** static models
are 2–8 MB and much faster, though less accurate, because words don't affect each other
([Model2Vec](https://github.com/MinishLab/model2vec)). They're worth testing only if MiniLM proves too slow.

## The proposed build

1. **Tag and chunk** with an averaged perceptron; it needs NLTK's tagger data (about 2.5 MB, so approval is
   needed). Measure first how many gold subjects and objects appear among the chunks: that is the ceiling on recall.
2. **Score sentences:** cue rules (WCL-style) plus kNN on MiniLM vectors against known fact sentences.
3. **Split clauses** with ported Graphene, ClausIE and MinIE rules, keeping negation and "typically" as labels.
4. **Classify each candidate pair** with a balanced random forest or logistic regression. The features: sentence
   and term vectors, cue words, word order, negation, and the distance between the terms.
5. **Grow the training data** Snowball-style, with weak labels from the rules; owner review is the final say.
6. **Score it** with the same harness, gold sets and metrics as the three readers before it.

## Addendum (2026-12-02): a tiny model under 50 MB

The owner asked for a tiny model, under 50 MB, to add to the pipeline.

**What exists:**
- No generative model under 50 MB is published for fact or triple extraction. The smallest found are about
  0.5B parameters (NuExtract-tiny, Qwen2.5-0.5B, SmolLM2-360M), hundreds of MB even when quantised.
  SmolLM2-135M's ONNX file is 540 MB.
- GLiNER relation models are 283 MB or more in int8 ([iunera](https://www.iunera.com/kraken/machine-learning-ai/gliner-neuro-symbolic-extractor-int8-onnx-schema-org-json-ld-java-python/));
  knowledgator/gliner-relex-multi-v1.0 is 1,275 MB.

**The key finding:** in [Sub-Billion, Super-Frontier](https://arxiv.org/abs/2606.22606) (June 2026), small models
fine-tuned on the task beat frontier LLMs at relation extraction (F1 0.83 vs 0.69). The authors say the gain comes
from **task adaptation, not generation**: a fine-tuned RoBERTa *encoder* also beat the frontier models, and model
size added little.

**Tiny encoders that fit** (fp32 sizes from the Hugging Face API; int8 is about a quarter):

| Model | Parameters | Size (fp32) | Size (int8, about) |
|---|---|---|---|
| prajjwal1/bert-tiny | 4M | 18 MB | 5 MB |
| prajjwal1/bert-mini | 11M | 45 MB | 12 MB |
| google/electra-small-discriminator | 14M | 54 MB | 14 MB |
| all-MiniLM-L6-v2 (already in ADAM) | 22M | — | 23 MB |
| google/t5-efficient-tiny (generative) | 16M | 62 MB | 16 MB |

**The design:** fine-tune one of these encoders as the step-4 relation classifier. Its input is the sentence with
the two candidate terms marked; its output is a kernel relation or "no fact". It plugs into the classical
pipeline, replacing the random forest.
- **Training cost:** tiny encoders train in minutes on a CPU with a few hundred MB of RAM, or on a free Kaggle or
  Colab GPU.
- **Inference:** an int8 ONNX file on the onnxruntime ADAM already has.
- **What it needs:** labelled data beyond the 80 gold facts: teacher drafts approved by the owner, plus public
  definition sets (DEFT, WCL, WFMALL; their licences must be checked).
