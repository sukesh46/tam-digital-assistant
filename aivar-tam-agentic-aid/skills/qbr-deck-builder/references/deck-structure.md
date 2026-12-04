# QBR deck structure (v1 — Tier A + Tier B)

Content and design language follow `assets/reference/Sample QBR.html`.
The deliverable is a native `.pptx`. Hover/click-through from the HTML do not
carry over; appendix pages become in-deck slides.

The QBR and the SBR share one master, `template.pptx`.

Legend: `D[...]` = key in `slide_data.json`.

| # | Slide | Recipe | Data | Tier |
|---|---|---|---|---|
| 1 | Cover | `slide_cover` | task | A |
| 2 | How to read this deck | `new_slide` + bullets | fixed | A |
| 3 | Agenda | `slide_agenda` | fixed | A |
| 4 | Section: Executive Overview | `slide_section` | - | A |
| 5 | Executive KPIs | KPI row + insights | `D.executive` | A |
| 6 | Urgent findings | bullets from facts | facts | A |
| 7 | Data coverage | `slide_table` | `D.coverage` | A |
| 8 | Section: Financial Analysis | `slide_section` | - | A |
| 9 | Monthly spend | line chart | `D.cost.monthly` | A |
| 10 | Spend by service | stacked bar | `D.cost.by_service` | A |
| 11 | Spend by account | table | `D.cost.by_account` | A |
| 12 | Commitments | line chart | `D.commitments` | A |
| 13 | Optimization opportunity | table | `D.optimization` | A |
| 14 | Section: Operational posture | `slide_section` | - | B |
| 15 | EC2 inventory | table | `D.inventory.ec2` | A |
| 16 | EC2 posture | table / insufficient | `D.inventory` | B |
| 17 | RDS and Aurora | table | `D.inventory.data_k8s` | B |
| 18 | ElastiCache | table / insufficient | `D.inventory` | B |
| 19 | EKS clusters | table | `D.inventory` | B |
| 20 | Section: Network | `slide_section` | - | B |
| 21 | Cross-account references | table | `D.cross_account` | B |
| 22 | Network findings | table / insufficient | `D.cross_account` | B |
| 23 | Section: Security and Trusted Advisor | `slide_section` | - | A |
| 24 | Trusted Advisor | chart | `D.trusted_advisor` | A |
| 25 | Flagged checks | table | `D.trusted_advisor` | A |
| 26 | IAM posture | table | `D.security` | A |
| 27 | Section: Support | `slide_section` | - | A |
| 28 | Support by category | bar | `D.support` | A |
| 29 | Recent cases | table | `D.support` | A |
| 30 | Recommendations and next steps (action + the fact it rests on, per bullet) | bullets | facts | A |
| 31–34 | Appendix tables | `slide_table_paged` | overflowing sections | A |
| 35 | Thank you | `slide_closing` | - | A |

## Not in v1 (Tier C — needs owner input)
Marketplace/GenAI spend breakdown, Partner-Led Support share, six-projects /
funding narrative judgement rules, DIY playbook pages, network architecture
diagram. Never fabricate these.

## Notes
- Use `slide_insufficient` when a section status is not `ok`.
- Use "customers", never the banned word.
- Cross-account evidence stays in S3; the deck shows grouped destination tables only.
