# Reader test data (Stage 5.1, #38)

## forallx-ch1.md

Chapter 1, "Arguments", of *forall x: Calgary. An Introduction to Formal Logic*, by P. D. Magnus, Tim Button, Robert
Trueman and Richard Zach, with Aaron Thomas-Bolduc. Licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

- **Source:** the book's HTML edition, <https://forallx.openlogicproject.org/html/Ch1.html>, downloaded 2026-11-30.
  The page's SHA-256 begins `04e9254a866ef9ce`.
- **Changes:**
  - converted to Markdown, keeping headings and paragraphs in reading order;
  - stopped before "Practice exercises";
  - mathematical symbols dropped (the "∴" in the first example argument).

## gold-forallx-ch1.draft.json

The gold facts for grading readers: subject, relation (from a fixed set), object, and the exact supporting quote with
its character offsets in `forallx-ch1.md`.
- **Drafted by Claude**, and to be checked one by one by the owner (DD.2: a person decides what counts as a fact).
- **The `not_claims` list** holds sentences the book quotes as examples but doesn't assert. A reader that extracts
  one of them is marked down.

The reviewed set will be saved as `gold-forallx-ch1.json`.
