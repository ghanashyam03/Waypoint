# ROADMAP.md - Known Limitations / Future Work

This file is the canonical home for work intentionally left beyond the local MVP.

## Calendar Intelligence
- Add Google Calendar free/busy utility helpers for richer availability calculations.
- Add event deduplication for imported calendar data.
- Consider calendar write/update operations only after the read-only MVP is stable.
- Allow custom work-hours preferences per weekday.

## Security Hardening
- Encrypt `secrets/token.json` at rest for production deployments.

## Memory And Context
- Expand vector similarity retrieval helpers around long-term memory records.
- Add LLM summarization for durable memory reflections.
- Add short-term memory sliding-window consolidation and working context summaries.
- Let the reasoning engine persist focus scores back into generated context snapshots.
- Add Redis eviction-state tests once memory pressure policies are implemented.

## Reasoning And LLM Output
- Fine-tune local chat templating formats.
- Consider structured JSON output schemas for LLM-assisted reasoning.
