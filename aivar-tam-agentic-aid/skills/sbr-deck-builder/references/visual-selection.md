# Choosing a visual (and when not to)

Not every row of fetched data deserves a chart. A QBR that charts everything
is harder to read than one that charts five things well. The code decides the
form with `choose_form(profile, kind)`; this file explains the reasoning so
your text matches the picture.

## The form follows the data

| The reader needs to | Form | Not |
|---|---|---|
| See a trend over 3+ periods | Line or column chart | A chart of 1-2 points: use a KPI and a sentence |
| See share of a total | Doughnut, at most 5 slices | A pie of 12 services: take the top 5 and "Other" |
| Compare categories | Bar chart, 2-8 bars | A bar chart of 30 items: that is a table |
| Spot gaps in a grid | Heatmap (`slide_heatmap`) | A chart; a grid reads faster |
| Judge one number against a target | KPI tile, or a gauge for the one headline figure | A gauge per percentage |
| See sequence or dates | Timeline | A timeline for one date: write the sentence |
| Look up exact values, or act on rows | Table, paged | A chart nobody will read row by row |
| Absorb a status | Rating chip with a text label | Colour with no label |

## When NOT to draw anything
- Fewer than three data points. Say it in a sentence.
- The section's status is not `ok`. Use `slide_insufficient`. Never draw a
  chart from one surviving account and imply it covers all of them.
- The rows exist for lookup, not comparison: inventory lists, the full
  recommendations list, recent cases. These belong in the appendix at the end
  of the deck, as tables.
- The visual would repeat what the KPI tile above it already says.
- You cannot state the takeaway in one line. A visual with no finding is
  decoration, and decoration costs the reader time.

## Every visual carries one takeaway
The slide title states the finding, not the subject:
- Good: "Spend rose 4.1%, driven by EC2"
- Bad: "Monthly spend"

## Budget
- At most two visuals on a slide.
- Roughly 40% to 60% of slides should carry a visual. `check_deck()` reports
  the ratio and warns outside 30-65%. A wall of charts reads no better than a
  wall of tables.
