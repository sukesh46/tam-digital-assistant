# Allowed helper API (everything else is forbidden)

All functions come from `from build_helpers import *`.

## Lifecycle
- `start_deck()` — opens the template, removes its sample slides.
- `slide_count()` — how many slides exist now. The harness compares this to the plan.
- `save_deck("qbr.pptx")` — writes the file.
- `prune_empty_placeholders()` — removes unfilled placeholders.
- `check_deck()` — JSON with `issues`, `warnings` and `visual_ratio`; `print()` it.

## One-call slide recipes (prefer these)
```python
slide_cover("Quarterly Business Review", "Customer name | Q4 2026")
slide_agenda(["Executive Overview", "Financial Analysis"])
slide_section("Financial Analysis")
slide_chart_with_insights("Spend rose 4.1% in Q4", cats, {"Total": vals},
                          ["Spend rose 4.1%"], kind="line",
                          source="Cost Explorer", period="Jul-Sep 2026")
slide_chart_with_insights("EC2 drove the increase", cats, series, bullets, stacked=True)
slide_table("Spend by account", headers, rows, source="Cost Explorer")
slide_table_paged("Compute inventory", headers, rows, source="EC2")   # long tables
slide_heatmap("Data coverage", sources, accounts, levels, legend=[...])
slide_insufficient("Cost Optimization Hub", "Cost Optimization Hub", reason, how_to_enable)
slide_closing("Thank you")
```
`kind` may be `"bar"`, `"line"`, `"pie"` or `"doughnut"`.

## Building blocks (for the exec summary and the recommendations slide)
```python
s = new_slide("Title Only_1"); set_title(s, "Executive summary")
add_kpi_row(s, [("Total spend", "$388.8K"), ("MoM change", "+4.1%")])
add_insights_box(s, ["bullet one", "bullet two"])
add_bullets(s, ["next step one"], 0.6, 2.0, 12.0, 4.0, size=16)
add_gauge(s, "Savings Plan coverage", 92.0, left=0.8, top=2.2)   # at most 1-2 per deck
add_progress_bar(s, "Accounts reviewed", 75.0, left=0.8, top=5.6)
add_rating_chip(s, "High", "high", left=6.0, top=2.4)
add_timeline(s, [("Mar 2027", "EKS 1.28 support ends")])
add_source_footer(s, "Cost Explorer", "Jul-Sep 2026")
set_notes(s, ["cost.mom_change: Spend rose 4.1% to $388.8K (Cost Explorer)"])
```

## Rules the helpers enforce (do not fight them)
- **Fit is automatic.** Titles and cells shrink, then wrap, then truncate with
  an ellipsis. Do not pre-shorten text to "help"; write it properly.
- **Tables never drop rows silently.** Pass every row to `slide_table_paged`
  and let it page. It titles pages "(1 of N)".
- Charts are capped at 6 series. Reduce to top-N plus "Other" before calling.
- Content area is y=2.0in to 6.5in, x=0.6in to 12.6in. Do not pass other values.
- Fonts never go below 10pt.
- Layout names you may use: `Title Slide_1`, `Title and Content_2`,
  `Section header_2`, `Title Only_1`, `68_Custom Layout`. No others.
- Charts and tables are native and editable. Never insert a picture.

## Forbidden
- `import pptx`, `Presentation(...)`, raw `shapes.add_*`, XML edits.
- Reading or writing any path other than `data/slide_data.json` and `qbr.pptx`.
- Network access, `subprocess`, `os.system`.
- Any number that does not appear in the FACTS you were given.

## Python gotchas (for the maintainers)
- python-pptx cannot duplicate slides; that is why recipes create slides from
  layouts rather than cloning template slides.
- `text_frame.text = ...` collapses run formatting; helpers set text on runs.
- Template layouts bake in the customer logo and footer. Do not try to remove
  them from the deck.
- python-pptx cannot insert SVG, and has no native waterfall, treemap or
  sunburst. A combined bar-and-line chart needs low-level XML. Do not attempt
  any of these; use a form from the list above.
