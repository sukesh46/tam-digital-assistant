# Allowed helper API (everything else is forbidden)

All functions come from `from build_helpers import *`.

## Lifecycle
- `start_deck()` -> opens the template, removes its sample slides.
- `save_deck("qbr.pptx")` -> writes the file.
- `check_deck()` -> JSON string with `issues`; `print()` it.
- `prune_empty_placeholders()` -> removes unfilled placeholders.

## One-call slide recipes (prefer these)
```python
slide_cover("Quarterly Business Review", "Customer name | Q4 2026")
slide_agenda(["Executive Overview", "Financial Analysis"])
slide_section("Financial Analysis")
slide_chart_with_insights("Monthly spend", cats, {"Total": vals}, ["Spend rose 4.1%"], kind="line")
slide_chart_with_insights("Spend by service", cats, series, bullets, stacked=True)
slide_table("Spend by account", headers, rows, note="Source: Cost Explorer")
slide_insufficient("Cost Optimization Hub", "Cost Optimization Hub", reason, how_to_enable)
slide_closing("Thank you")
```

## Building blocks (only for slides 4 and 24)
```python
s = new_slide("Title Only_1"); set_title(s, "Executive summary")
add_kpi_row(s, [("Total spend", "$388.8K"), ("MoM change", "+4.1%")])
add_insights_box(s, ["bullet one", "bullet two"])
add_bullets(s, ["next step one"], 0.6, 2.0, 12.0, 4.0, size=16)
add_text(s, "text", 0.6, 6.45, 12.0, 0.3, size=10)
```

## Rules the helpers already enforce (do not fight them)
- Tables show at most 12 rows. Pass the top rows only.
- Charts and tables are native and editable. Never insert pictures.
- Content area is y=2.0in to 6.5in. Do not pass other `top` values.
- Layout names you may use: `Title Slide_1`, `Title and Content_2`,
  `Section header_2`, `Title Only_1`, `68_Custom Layout`. No others.

## Forbidden
- `import pptx`, `Presentation(...)`, raw `shapes.add_*`, XML edits.
- Reading or writing any path other than `data/slide_data.json` and `qbr.pptx`.
- Network access, `subprocess`, `os.system`.

## Python gotchas (for the maintainers)
- python-pptx cannot duplicate slides; that is why recipes create slides from
  layouts instead of cloning template slides.
- `text_frame.text = ...` collapses run formatting; helpers set text on runs.
- Template layouts bake in the customer logo and footer. Do not try to remove
  them from the deck.
