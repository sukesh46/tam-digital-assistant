# Propose only — corrected `.cursor/rules/qbr.mdc`

**Status:** ask before editing `workload-graph/.cursor/rules/qbr.mdc`.

Current globs point at `src/qbr/**`, which does not exist in this monorepo. Proposed file:

```markdown
---
description: QBR / SBR deck generator ground rules
globs:
  - aivar-tam-agentic-aid/skills/qbr-deck-builder/**
  - aivar-tam-agentic-aid/skills/sbr-deck-builder/**
  - aivar-tam-agentic-aid/skills/_shared/**
  - aivar-tam-agentic-aid/agent/llm/prompts/**
  - aivar-tam-agentic-aid/agent/pipeline/reports.py
  - aivar-tam-agentic-aid/tests/**/test_*qbr*
  - aivar-tam-agentic-aid/tests/**/test_*sbr*
  - aivar-tam-agentic-aid/tests/**/test_deck*
  - aivar-tam-agentic-aid/tests/**/test_reports*
---

# QBR / SBR ground rules

- Read-only against AWS. No mutating CLI, no IAM creates, no stack deploys from the agent.
- Never print, log, or commit credentials. Refer to profiles by name only.
- Mask 12-digit account IDs (`****1234`). Never send a raw account ID to the LLM.
- Say "customers", never the plural of the boto3 service-handle word.
- Ask before destructive actions or changes outside this repo.
- STOP points in the implementation brief require human confirmation before continuing.
```
