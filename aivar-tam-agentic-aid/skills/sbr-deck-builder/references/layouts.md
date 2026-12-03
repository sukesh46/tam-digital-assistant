# Template layouts (verified by scanning the reference template)

Slide size 13.33 x 7.5 in. 62 layouts, 1 master. Most are picture-placeholder
layouts for screenshots; this solution uses only the five below.

| Layout name | Placeholders (idx:type) | Used for |
|---|---|---|
| `Title Slide_1` | 0:TITLE, 10:BODY | Cover (title + subtitle) |
| `Title and Content_2` | 10:OBJECT, 0:TITLE, 11:BODY | Agenda (list in idx 10) |
| `Section header_2` | 10:DATE, 0:TITLE | Section dividers (title only) |
| `Title Only_1` | 0:TITLE | All data slides (charts, tables, KPIs) |
| `68_Custom Layout` | 0:TITLE, 10:BODY | Closing slide |

Observed in the original template: section order is Executive Overview,
Engagements Utilization, Financial Analysis, Operational Analysis, Trusted
Advisor Analysis, Support Analysis, then three closing slides. Data slides in
the original are screenshots placed in `Title and Content_1` (idx 10 OBJECT);
this solution replaces them with native charts and tables on `Title Only_1`.

Layout geometry measured from renders: title band roughly y=1.0 to 1.7 in,
footer rule at about y=6.75 in, decorative bar on the far right edge
(keep content left of x=12.8 in). Layouts bake in the customer logo and a
confidentiality footer.

To re-inspect layouts at any time inside the sandbox: `print(list_layouts())`.
