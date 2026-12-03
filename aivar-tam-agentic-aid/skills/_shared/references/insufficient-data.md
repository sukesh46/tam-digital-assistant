# Insufficient data: wording and behaviour

A deck must ALWAYS be produced. Missing data is shown, never hidden, never
estimated. Use `slide_insufficient(title, source, reason, how_to_enable)`.

| Status | `reason` text | `how_to_enable` text |
|---|---|---|
| `insufficient` | use the section's own `reason` verbatim | use the section's own `how_to_enable` verbatim |
| `denied` | "The review role does not have permission to read this source." | "Ask the customer to update the read-only review role." |
| `error` | "This source could not be read during this run." | "Re-run the review. If it repeats, contact the TAM team." |

Examples of verbatim reasons produced by the collectors:
- Cost Explorer: "Cost Explorer is not enabled in this account or has no data yet."
- Cost Optimization Hub: "Cost Optimization Hub is not enrolled in this account."
- Trusted Advisor: "Trusted Advisor checks need a Business, Enterprise On-Ramp or Enterprise Support plan."
- Support cases: "The Support API needs a Business, Enterprise On-Ramp or Enterprise Support plan."

## Never do
- Never write a number, trend or recommendation for an insufficient section.
- Never write "N/A" or leave a slide blank.
- Never apologise in slide text. State facts and next step.

## Exec summary (slide 4) when data is thin
KPIs whose source is insufficient show the value "n/a" with the label kept.
The insight bullets say which sources were unavailable.
