# factreader: wider training data, multi-pass reading, and trust without review

**Status:** a plan, 2026-12-07, for Stage 5.1 (#38). It hasn't been built yet.

The owner has asked for four things:
1. read any kind of book (programming docs, fiction, philosophy, psychology, science…);
2. train only on permissively licensed data;
3. keep getting smarter with every book;
4. stop having the owner approve every fact, and read each book in several passes, from different angles, as many
   as are cheap.

## 1. Training data

Licences were checked on 2026-12-07: GitHub's licence field, the dataset's README, or its Hugging Face card.
Everything is downloaded **on Colab**, not on the laptop.

| Dataset | Licence | What it teaches | Kind of writing |
|---|---|---|---|
| [DocRED](https://github.com/thunlp/DocRED) | MIT | 96 relation types, human-labelled, **across sentences** in 5,053 documents | Wikipedia: every topic |
| [CodRED](https://github.com/thunlp/CodRED) | MIT | relations **across documents** | Wikipedia |
| [FewRel](https://github.com/thunlp/FewRel) (have) | MIT | instance of, part of, same as | Wikipedia |
| [GenericsKB](https://huggingface.co/datasets/community-datasets/generics_kb) | CC BY 4.0 | 3.4M general statements ("trees remove carbon dioxide…") | science, everyday life |
| [LitBank](https://github.com/dbamman/litbank) | CC BY 4.0 | characters, places and **who "he/she/they" refers to**, in 100 novels | fiction |
| Wikidata | CC0 (public domain) | facts about almost everything, including programming languages and libraries | labels any text automatically (see below) |
| WordNet | WordNet licence (permissive) | "is a kind of" for about 117,000 English concepts | general vocabulary |
| [ConceptNet](https://github.com/commonsense/conceptnet5) | CC BY-SA 4.0 (share-alike) | commonsense relations: is a, part of, used for, has property | everyday knowledge |
| DEFT (have) | CC BY-NC-SA 4.0 (non-commercial) | definitions in textbooks | science, psychology, sociology… |

**Gaps:**
- **No labelled dataset exists for programming docs, philosophy or psychology** with a usable licence. The searches
  found API knowledge-graph research, but no public dataset of labelled facts.
- **We'd build these by distant supervision** (Snorkel-style, see the earlier note): take text that's free to use,
  and label any sentence that mentions two things a knowledge base already links.
  - **Programming:** the Python docs (PSF licence) and MIT/BSD library docs, labelled with Wikidata (e.g. "NumPy —
    instance of — Python library") and with the docs' own structure (`class X(Base)` means X is a kind of Base;
    "Returns:" sections).
  - **Philosophy and psychology:** OpenStax *Introduction to Philosophy* and *Psychology 2e* (CC BY 4.0), labelled
    with Wikidata and WordNet. Teacher drafts can also be used here, since these texts are public.
  - **Older literature and philosophy:** Project Gutenberg's public-domain texts, unlabelled at first. They're for
    self-training (section 4).
- **The share-alike and non-commercial datasets** (ConceptNet, DEFT) are fine for ADAM. A model trained on them
  must keep their terms if it's published with the standalone repo, or be retrained without them.

**Balance:** round 2 showed that public data can drown out the domain we care about. Each source is capped and
weighted so that no single dataset dominates, and the owner's approved facts carry the most weight.

## 2. Reading in passes

Each pass reads the same book from a different angle and adds evidence to the facts found so far.

| Pass | Angle | Finds |
|---|---|---|
| 1. Sentence | each sentence alone | what a sentence states outright |
| 2. Context | neighbouring sentences, headings, lists, and who "it/they/this" refers to | facts split across sentences ("Shouting matches… *they* are just disagreements"; "so, hence, thus" under the heading "conclusion indicator words") |
| 3. Whole book | a glossary of every term found so far, then every place each term appears | definitions spread over chapters, terms used before they're defined, a term's later uses |
| 4. Patterns | the wordings that produced trusted facts, turned into patterns and run over the book again (Snowball) | facts phrased the way this author phrases things |
| 5. Reasoning | the facts themselves, through the kernel's rules | what follows but isn't written: chains of "is a kind of", inherited properties, contradictions, near-duplicate concepts, links to other books |

- **When reading stops:** at a fixed point, when a full round adds nothing new, rather than after a set three. The
  passes are cheap, so the round can repeat (with a cap). Pass 4 and pass 5 can feed new facts back into passes
  3–5.
- **Pass 5 finds what humans might miss:** consequences across hundreds of pages, and contradictions between
  chapters or books. These are labelled **inferred**, not **stated**, and they carry the evidence chain that
  produced them.
- **Speed:** stages 1–3 measured about 0.03 s a page. The encoder adds milliseconds a sentence. Passes 4 and 5 work
  on the extracted facts, not the text, so a few rounds per book should cost seconds. **This still needs measuring.**

## 3. Trust without approving every fact

Each fact gets a **trust score** from evidence, not from a person:

- the classifier's confidence;
- **agreement across passes and angles**: a fact found from two angles is stronger than one found from one;
- **repetition**: the same fact stated several times, or in several books;
- **consistency** with what ADAM already knows. Support raises trust; a contradiction sends the fact to the
  conflicts list.

| Tier | Trust | What happens |
|---|---|---|
| Accepted | high | goes into memory automatically, marked "read, not reviewed", with its source sentence, so it can be undone |
| Tentative | medium | kept and usable, clearly marked as tentative; promoted if later passes or books confirm it |
| Held | low, or contradicts known facts | not used. The owner sees only the **contradictions**, plus a **small random audit sample** per book (about 20 facts, a few minutes) |

- **The audit sample measures precision.** If accepted facts start failing it, the thresholds tighten
  automatically, so the owner checks a sample, not everything.
- **The thresholds are calibrated** on the frozen gold sets (forall x, GEB). "High trust" must mean at least 90%
  correct there before anything is accepted automatically.

## 4. Getting smarter with each book (self-training)

- **What becomes training data:**
  - accepted facts that were found from at least two angles;
  - audit answers;
  - resolved contradictions.
- **Retraining** runs on Colab every so often, and the new model comes back to the laptop.
- **Guards against learning its own mistakes:**
  - it never trains on tentative or held facts;
  - every retrained model must beat the previous one on the frozen gold sets, or it's discarded;
  - the audit sample keeps measuring real precision.

## 5. Build order

1. **Encoder:** fine-tune the tiny encoder on Colab with the balanced data mix (BERT-mini; the int8 ONNX export
   comes back).
2. **Trust:** trust scores and tiers, calibrated on the gold sets.
3. **Passes 2 and 3:** context (coreference using LitBank's training, headings, lists) and the whole-book glossary
   pass.
4. **Patterns and reasoning:** pass 4, Snowball patterns; pass 5, the kernel's rules over the extracted facts.
5. **Self-training:** the audit page and the self-training loop.
6. **Distant-supervision sets:** for programming docs, philosophy and psychology.
