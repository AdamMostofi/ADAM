# Reading books into facts: alternatives after Stage 5.1

**Status:** research note, 2026-12-01, for the owner's decision on Stage 5.1 (#38).

## Where Stage 5.1 left us

Three small local readers were scored against 80 owner-approved facts
([comparison](../measurements/2026-12-01-reader-comparison.json)):

| Reader | Primer | GEB | Notes |
|---|---|---|---|
| Rules on spaCy | F1 0.18 | 0.00 | instant, 151 MB |
| Needle as installed | 0.00 | 0.00 | 90 s a page |
| NuExtract-1.5-tiny | 0.09 | 0.04 | 28 s a page, 570 MB |
| Needle trained | n/a | n/a | crashed WSL twice while compiling |

**What worked** was a strong model drafting the facts and the owner checking them: 80 of 80 approved.

## Alternatives found

### 1. Small encoder models for entities and relations (GLiNER2, GLiREL, ReLiK)

These are encoder models, not chat models: they label spans of text instead of writing text, which makes them faster
and smaller.
- **GLiNER2** extracts entities and relations together, with relation types you name at run time. That means it
  could be asked for the kernel's own relations (instance_of, subclass_of…).
- **GLiREL** classifies relations between entities you've already found.
- **ReLiK** (Sapienza NLP) claims state-of-the-art relation extraction "on an academic budget", up to 40× faster
  than competitors.
- **Sizes found:**
  - GLiNER2 base: 834 MB; its ONNX export (antflydb/gliner2-base-v1) is 825 MB.
  - GLiREL large: 1.9 GB.
  - GLiNER small, as int8 ONNX: 183 MB, but it finds entities only.
- **The cost:** all of them normally need PyTorch, roughly 700 MB more. An ONNX export runs on the onnxruntime ADAM
  already has, but the decoding logic would have to be written for it.
- **A known limit:** one experiment reports GLiNER2's relation recall falling to zero past about 400 words, so text
  has to be fed in small pieces.

### 2. Pattern rules for definitions (Hearst patterns)

Patterns like "X is a Y", "X is defined as Y" and "Y such as X" are the classic way to find is-a and definitions.
- **The trade-off:** the literature is consistent that this gives high precision but low recall, because
  definitions are phrased in too many ways.
- **Its use here:** cheap and transparent, so it's good for finding candidate sentences, not for complete reading.

### 3. Teacher–student distillation (the method the research favours)

A strong model, the "teacher", labels text; validators filter its labels; and a small "student" model is fine-tuned on
the result.
- **Distill-SynthKG** (arXiv 2410.16597) trains small models on synthetic document–graph pairs, so that they build a
  knowledge graph in one pass.
- **A KaLLM 2024 paper** reports small fine-tuned models outperforming GPT-family baselines at triple extraction.
- **Where training runs:** it needs a GPU, which this laptop lacks (Stage 5.1 proved local training crashes WSL).
  Free GPU time exists on Kaggle (a weekly free quota) and Google Colab. The laptop then only runs the small trained
  model.

### 4. A sub-1B model already fine-tuned for knowledge graphs

**tiny-graph-extractor** is an LLM under 1B parameters, fine-tuned to output (head, relation, tail) JSON. It is
smaller than a 3B model, but it is still a generative model of the NuExtract-tiny kind, which scored poorly here.

## What this suggests

No off-the-shelf small model reads books well. The research's answer is to **train** small models on good examples,
which is what the owner's approved facts are. A plan that fits ADAM:

1. **Read with a teacher now.** For books the owner is happy to share, Claude drafts facts and the owner approves
   them, as in Stage 5.1. Private books wait.
2. **Every approved fact becomes training data,** together with the sentence it came from.
3. **Train the student on a free GPU elsewhere** (Kaggle or Colab) once a few hundred facts exist: a small model
   such as Needle, or an encoder such as GLiNER2. Download only the small trained result, and score it against the
   gold set.
4. **Run the student locally** once it beats the gold-set bar; the teacher is then needed less and less.
5. **Optionally, use pattern rules** to pick candidate sentences cheaply, so that review is faster.

## Sources

- GLiNER: https://github.com/urchade/GLiNER
- GLiREL: https://github.com/jackboyla/GLiREL · paper https://arxiv.org/abs/2501.03172
- ReLiK: https://arxiv.org/abs/2408.00103 · https://pypi.org/project/relik/
- GLiNER2 on a laptop CPU, and the 400-word limit: https://github.com/johnymontana/extraction-knowledge-graph-experiments
- tiny-graph-extractor: https://github.com/rst0070/tiny-graph-extractor
- KGGen: https://arxiv.org/html/2502.09956v2
- DeepKE: https://github.com/zjunlp/DeepKE
- Distill-SynthKG: https://arxiv.org/abs/2410.16597
- Fine-tuned small models for triple extraction (KaLLM 2024): https://aclanthology.org/2024.kallm-1.12.pdf
- Distilling step-by-step: https://arxiv.org/pdf/2305.02301
- Definition extraction, patterns and their limits: https://preview.aclanthology.org/fix_video/P10-1134.pdf
- Model sizes from the Hugging Face API, 2026-12-01: fastino/gliner2-base-v1, antflydb/gliner2-base-v1,
  onnx-community/gliner_small-v2.1, jackboyla/glirel-large-v0, Babelscape/rebel-large.
