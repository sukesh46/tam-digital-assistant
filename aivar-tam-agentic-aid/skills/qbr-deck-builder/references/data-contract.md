# `slide_data.json` contract

Produced by the deterministic normaliser (NOT by you). Always valid JSON.
Every section has the same envelope:

```json
{
  "status": "ok | insufficient | denied | error",
  "reason": "human readable, present when status != ok",
  "how_to_enable": "one sentence, present when status == insufficient",
  "as_of": "2026-11-26T08:00:00Z",
  "data": { },
  "facts": [
    {"id": "cost.mom_change", "text": "Spend fell 8.3% month over month, to $11.0K.",
     "value": "-8.3", "unit": "%", "direction": "down", "source": "cost", "severity": "watch"}
  ],
  "profile": {
    "has_data": true, "row_count": 5, "pages_needed": 1, "truncated_count": 0,
    "series_count": 1, "categories_count": 3, "max_label_len": 12, "period_points": 3
  }
}
```

Read `section["status"]` BEFORE touching `section["data"]`.
Every number you write must appear in a fact's `text` (see `facts-and-insights.md`).
`profile` describes shape only — use it with the slide plan; do not invent rows.

## Sections and their `data` shapes

- `meta`: `{customer, period_label, accounts: [ids], generated_at}` (no envelope)
- `executive.data`: `{total_spend_usd, mom_change_pct, sp_ri_coverage_pct, accounts_covered, sources_ok, sources_total}`
- `coverage.data`: `{rows: [{source, scope, status, note}]}`
- `cost.data`:
  - `monthly: {categories: ["2026-06",...], series: {"Total": [..]}}`
  - `by_service: {categories: [months], series: {"EC2": [..], "RDS": [..], "Other": [..]}}`
  - `by_account: {headers: [...], rows: [[account_id, "$12.3K", "10.0%"], ...]}`
- `commitments.data`: `{categories: [months], series: {"SP coverage %": [..], "SP utilization %": [..], "RI utilization %": [..]}}`
- `optimization.data`: `{total_monthly_savings_usd, top: {headers, rows}}`
- `inventory.data`: `{ec2: {headers, rows}, data_k8s: {headers, rows}}`
- `trusted_advisor.data`: `{by_category: {categories, series: {"OK":[..],"Warning":[..],"Error":[..]}}, flagged: {headers, rows}}`
- `security.data`: `{iam: {headers, rows}}`
- `support.data`: `{by_category: {categories, series}, by_severity_month: {categories, series}, recent: {headers, rows}}`

All numbers in `series` are plain floats. All `rows` cells are ALREADY
formatted strings (money as `$12.3K`, percent with one decimal).

## Per-account partial results
Sections that fan out by account include `per_account_status` inside `data`:
`{"<account_id>": "ok|denied|not_enabled|error"}`. If at least one account is
`ok`, the section status is `ok`; mention the gap in the slide's insight
bullets: "N of M accounts could not be read".
