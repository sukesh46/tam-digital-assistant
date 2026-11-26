---
name: qbr-deck-builder
description: Build a branded Quarterly Business Review (QBR) PowerPoint for an AWS customer from pre-collected, normalised data, using python-pptx inside the AgentCore Code Interpreter. Use whenever asked to generate or rebuild a QBR/SBR deck.
---

# QBR deck builder

You build a QBR deck by writing SHORT Python snippets that call helper functions.
You never fetch data, never call AWS, and never invent numbers.

## Inputs you have
- `data/slide_data.json` (inside the sandbox): slide-ready data, one block per
  section, each with a `status` of `ok`, `insufficient`, `denied` or `error`.
  Read `references/data-contract.md` for the exact shape.
- `template.pptx` and `build_helpers.py`, already uploaded next to your code.
- The customer name and review period, given in the task.

## How to work (follow in order)
1. Run `from build_helpers import *` then `start_deck()`. Do this once.
2. Read `references/deck-structure.md`. It lists the slides in order. Build them
   in that order, one snippet per slide or per small group of slides.
3. For every section, check its `status` first:
   - `ok` -> use the recipe named in deck-structure.md.
   - anything else -> call `slide_insufficient(...)`. Read
     `references/insufficient-data.md` for the exact wording. Never skip the
     slide and never fill it with made-up values.
4. Write insights as 2 to 4 short bullets that only restate numbers present in
   the data. If you cannot state a fact from the data, do not state it.
5. When all slides exist, run `prune_empty_placeholders()` then `print(check_deck())`.
   If `issues` is not empty, fix the named slide by shortening text, then re-run.
6. Finish with `save_deck("qbr.pptx")`. Do nothing after saving.

## Hard rules
- Use ONLY functions listed in `references/python-pptx-rules.md`. Do not import
  python-pptx directly and do not write raw shape code.
- One slide per recipe call. Keep each snippet under 40 lines.
- Titles: 45 characters or fewer. Insight bullets: 90 characters or fewer.
- Money is formatted as `$12.3K` or `$1.2M`; percentages with one decimal.
- Use the word "customers", never "clients".
- Never print or include account IDs beyond the 12-digit ID given in the data,
  and never include credentials, ARNs or role names in any slide.
- If a snippet raises an error, read the message, fix only that snippet, retry
  at most twice, then call `slide_insufficient(...)` for that slide and move on.

## Reference files (read only when needed)
- `references/deck-structure.md` - slide order, recipe per slide, data keys.
- `references/layouts.md` - template layout names; you rarely need this.
- `references/data-contract.md` - JSON shape of `slide_data.json`.
- `references/insufficient-data.md` - wording for missing data.
- `references/python-pptx-rules.md` - the allowed helper API with examples.
- `references/design-tokens.md` - colours, type, spacing rules.
