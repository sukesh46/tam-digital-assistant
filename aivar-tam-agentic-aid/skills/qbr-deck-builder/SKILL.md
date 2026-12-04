---
name: qbr-deck-builder
description: Build a branded Quarterly Business Review (QBR) PowerPoint for an AWS customer from pre-collected, normalised data, using python-pptx inside the AgentCore Code Interpreter. Content and design language follow assets/reference/Sample QBR.html; the deliverable is always a .pptx.
---

# QBR deck builder

A QBR is the quarterly operating review: the period's cost, operational posture,
security, and support findings for the selected accounts, each with a next step for the
TAM and the customer. It is not the strategic whole-estate review (that is the SBR, with
its own skill). Build the QBR structure below and do not borrow slides from the SBR.

You build a QBR deck by writing SHORT Python snippets that call helper functions.
You never fetch data, never call AWS, and never invent numbers.

## Inputs you have
- `data/slide_data.json` (inside the sandbox): slide-ready data, one block per
  section, each with a `status` of `ok`, `insufficient`, `denied` or `error`,
  plus `facts` and `profile`. Read `../_shared/references/data-contract.md`.
- A slide plan for the section with the FORM (chart, table, KPI or text).
- `template.pptx` and `build_helpers.py`, already uploaded next to your code.
  (The same master template is used for both QBR and SBR.)
- The customer name and review period, given in the task.

## How to work (follow in order)
1. Run `from build_helpers import *` then `start_deck()`. Do this once.
2. Read `references/deck-structure.md`. Build slides in that order.
3. For every section, check its `status` first:
   - `ok` -> use the recipe named in deck-structure.md.
   - anything else -> call `slide_insufficient(...)` per
     `../_shared/references/insufficient-data.md`. Never invent values.
4. Insight bullets: every number from a fact's `text` only. See
   `../_shared/references/facts-and-insights.md`.
   Recommendations (slide 30): each bullet is one action plus the fact it rests on,
   copied from that fact's `text`. Name the service, account or check. Never state a
   saving, date, or count that is not in a fact, and write nothing for a section whose
   status is not `ok`.
5. Source footer and speaker notes on every data slide.
6. `prune_empty_placeholders()` then `print(check_deck())`.
7. Finish with `save_deck("qbr.pptx")`.

## Hard rules
- Use ONLY functions in `references/python-pptx-rules.md`.
- Use the word "customers", never the plural of the boto3 service-handle word.
- Never include credentials, ARNs or role names.
- Titles state the finding; bullets ≤ 90 characters; titles ≤ 58 characters.
- Stay within the allowed visuals for each planned slide.

## Reference files
- `references/deck-structure.md`
- `references/layouts.md`
- `references/python-pptx-rules.md`
- `references/visual-selection.md`
- `../_shared/references/data-contract.md`
- `../_shared/references/insufficient-data.md`
- `../_shared/references/design-tokens.md`
- `../_shared/references/facts-and-insights.md`
- `assets/reference/Sample QBR.html` — content/design reference only (not executed).
