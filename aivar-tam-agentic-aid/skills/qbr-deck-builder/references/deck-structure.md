# Deck structure (whole template structure, in order)

This mirrors the section flow of the reference SBR template: cover, agenda,
then six sections, then a close. Every section ALWAYS produces its slides,
even when data is missing (use `slide_insufficient`).

Legend: `D[...]` = key in `slide_data.json`. "Recipe" = helper to call.

| # | Slide | Recipe | Data |
|---|---|---|---|
| 1 | Cover: "Quarterly Business Review", subtitle = customer name + period | `slide_cover` | task text |
| 2 | Agenda: the six section names | `slide_agenda` | fixed |
| 3 | Section: Executive Overview | `slide_section` | - |
| 4 | Executive summary KPIs: total spend, MoM change, SP/RI coverage, accounts covered, sources available | `new_slide("Title Only_1")` + `set_title` + `add_kpi_row` + `add_insights_box` | `D.executive` |
| 5 | Data coverage: which sources were collected (table: source, scope, status, note) | `slide_table` | `D.coverage` |
| 6 | Section: Engagements and Utilization | `slide_section` | - |
| 7 | Support engagement summary (cases by category, bar) | `slide_chart_with_insights` | `D.support.by_category` |
| 8 | Section: Financial Analysis | `slide_section` | - |
| 9 | Monthly spend trend (line, last 6 months) | `slide_chart_with_insights(kind="line")` | `D.cost.monthly` |
| 10 | Spend by service, top 5 + Other (stacked bar by month) | `slide_chart_with_insights(stacked=True)` | `D.cost.by_service` |
| 11 | Spend by account (table) | `slide_table` | `D.cost.by_account` |
| 12 | Savings Plans and RI coverage and utilization (line) | `slide_chart_with_insights(kind="line")` | `D.commitments` |
| 13 | Cost optimization recommendations (table, top 10) | `slide_table` | `D.optimization.top` |
| 14 | Section: Operational Analysis | `slide_section` | - |
| 15 | Compute inventory (table by account: EC2 running, Graviton %, previous-gen count) | `slide_table` | `D.inventory.ec2` |
| 16 | Databases and Kubernetes (table: RDS Multi-AZ, engine versions, EKS versions and support end) | `slide_table` | `D.inventory.data_k8s` |
| 17 | Section: Trusted Advisor Analysis | `slide_section` | - |
| 18 | Trusted Advisor summary by category (stacked bar: ok / warning / error) | `slide_chart_with_insights(stacked=True)` | `D.trusted_advisor.by_category` |
| 19 | Flagged checks (table: check, severity, resources) | `slide_table` | `D.trusted_advisor.flagged` |
| 20 | Security posture: IAM (root MFA, root keys, key age, password policy) | `slide_table` | `D.security.iam` |
| 21 | Section: Support Analysis | `slide_section` | - |
| 22 | Cases by severity and month (stacked bar) | `slide_chart_with_insights(stacked=True)` | `D.support.by_severity_month` |
| 23 | Recent cases (table: date, severity, category, subject, status) | `slide_table` | `D.support.recent` |
| 24 | Recommendations and next steps (3 to 5 bullets derived ONLY from the data above) | `new_slide` + `add_bullets` | all |
| 25 | Close: "Thank you" | `slide_closing` | - |

## Notes
- Slide 24 may only cite facts present in `slide_data.json`. If most sections
  are insufficient, say so: "Most sources were not enabled; enable them to get
  a full review" and list which ones.
- When a section's data is `insufficient`, build the SAME number of slides as
  the table above but use `slide_insufficient`. Do not collapse them into one.
  (Exception: for a section with two slides, one insufficient slide is enough
  and the second is skipped. The sections affected are 7+22, 18+19, 15+16,
  and 12+13.)
- Account IDs appear only in tables, never in titles.
- The deck is complete only after slide 25 is created.
