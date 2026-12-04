---
name: sbr-deck-builder
description: Build a branded Strategic Business Review (SBR) PowerPoint for an AWS customer from pre-collected, normalised data, using python-pptx inside the AgentCore Code Interpreter. Use whenever the requested report type is SBR. For a QBR request use qbr-deck-builder instead.
---

# SBR deck builder

An SBR is the strategic, whole-estate review: where spend and risk sit across the
selected accounts and what to change. It is not the quarter-by-quarter operating
review (that is the QBR, with its own skill). Build the SBR structure below and do not
borrow slides from the QBR.

You build an SBR deck by writing SHORT Python snippets that call helper functions.
You never fetch data, never call AWS, and never invent numbers.

## Inputs you have
- `data/slide_data.json` (inside the sandbox): slide-ready data, one block per
  section, each with a `status` of `ok`, `insufficient`, `denied` or `error`,
  plus `facts` (the only numbers you may write) and `profile` (the shape of
  the data). Read `../_shared/references/data-contract.md` for the exact shape.
- A slide plan for the section, naming each slide and the FORM it must take
  (chart, table, KPI or text). The form was decided in code from the profile.
  Build what the plan says; do not substitute another form.
- `template.pptx` and `build_helpers.py`, already uploaded next to your code.
- The customer name and review period, given in the task.

## How to work (follow in order)
1. Run `from build_helpers import *` then `start_deck()`. Do this once.
2. Read `references/deck-structure.md`. It lists the slides in order. Build them
   in that order, one snippet per slide or per small group of slides.
3. For every section, check its `status` first:
   - `ok` -> use the recipe named in deck-structure.md.
   - anything else -> call `slide_insufficient(...)`. Read
     `../_shared/references/insufficient-data.md` for the exact wording. Never skip the
     slide and never fill it with made-up values.
4. Write insights as 2 to 4 short bullets. **Every number must be copied from
   a fact's `text`.** You may add at most one sentence of your own per section,
   and it must contain no digits. Read `../_shared/references/facts-and-insights.md`.
   A validator checks every number you write; an invented one is discarded.
5. Give every data slide a source footer and speaker notes:
   `source=` and `notes=` on the recipe, or `add_source_footer` / `set_notes`.
6. When all slides exist, run `prune_empty_placeholders()` then
   `print(check_deck())`. If `issues` is not empty, fix the named slide and
   re-run. `warnings` are acceptable but worth one attempt.
7. Finish with `save_deck("sbr.pptx")`. Do nothing after saving.

## Hard rules
- Use ONLY functions listed in `references/python-pptx-rules.md`. Do not import
  python-pptx directly and do not write raw shape code.
- One slide per recipe call. Keep each snippet under 40 lines.
- Titles state the FINDING, not the subject: "Spend rose 4.1%, driven by EC2",
  not "Monthly spend". Keep them under 58 characters; the helpers shrink and
  wrap, but a long title still crowds the slide.
- Insight bullets: 90 characters or fewer.
- Pass every row to `slide_table_paged` for anything that might be long. Never
  pre-trim a list to make it fit; the helper pages it and reports the rest.
- Not every section needs a visual. Read `references/visual-selection.md`
  before deciding anything about charts.
- Money is formatted as `$12.3K` or `$1.2M`; percentages with one decimal.
- Use the word "customers", never the plural of the boto3 service-handle word.
- Never print or include account IDs beyond the 12-digit ID given in the data,
  and never include credentials, ARNs or role names in any slide.
- If a snippet raises an error, read the message, fix only that snippet, retry
  at most twice, then call `slide_insufficient(...)` for that slide and move on.

## Reference files (read only when needed)
- `references/deck-structure.md` - slide order, recipe per slide, data keys.
- `references/layouts.md` - template layout names; you rarely need this.
- `../_shared/references/data-contract.md` - JSON shape of `slide_data.json`.
- `../_shared/references/insufficient-data.md` - wording for missing data.
- `references/python-pptx-rules.md` - the allowed helper API with examples.
- `../_shared/references/design-tokens.md` - colours, type, spacing rules.
- `../_shared/references/facts-and-insights.md` - what you may write, and why.
- `references/visual-selection.md` - which visual to use, and when not to.
