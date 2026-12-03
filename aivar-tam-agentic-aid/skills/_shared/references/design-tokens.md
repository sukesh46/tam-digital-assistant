# Design tokens for the DECK (the web UI has its own tokens in the instructions)

| Token | Value | Use |
|---|---|---|
| NAVY | #232F3E | KPI tiles, insight box, table body rows |
| NAVY_DEEP | #161E2D | alternate table rows |
| ORANGE | #FF9900 | table header, KPI values, first chart series |
| PURPLE | #8A3FFC | second chart series |
| GREEN | #1D8102 | third series, "ok" |
| CYAN | #00A1C9 | fourth series |
| RED | #D13212 | errors, "Error" series |
| AMBER | #E8A400 | warnings, insufficient-data panel border |
| PANEL | #F6F8FA | insufficient-data panel fill |
| HAIRLINE | #D6DCE3 | chart gridlines |
| HEAT_RAMP | #ECF0FB #BCC9EE #7591DF #2850C7 | heatmap cells, gauge fill, progress bars (same ramp as the web UI) |

These come from the reference decks (navy panels with orange, purple, green and
cyan series inside a white and blue branded shell). They are visual estimates
from rendered slides, not read from the template's theme. If the owners supply
a brand guide, update `build_helpers.py` and this file together.

Type: the template theme font is used automatically for titles. Body text in
helpers is 10 to 24 pt. Never go below 10 pt.

Density: tables page automatically (`slide_table_paged`) rather than being
capped at 12 rows; max 6 insight bullets; max 6 chart series; max 2 visuals
per slide; 40-60% of slides should carry a visual.

Contrast: heatmap cells at ramp level 3 or 4 use white text, levels 1 and 2
use ink. A rating chip always shows its label; colour is never the only
signal, because colour alone fails colour-blind readers and greyscale prints.
