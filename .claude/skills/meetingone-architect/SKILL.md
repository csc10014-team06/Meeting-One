---
name: meetingone-architect
description: Architecture design for LLM-based features and systems in MeetingOne — choose workflow vs agent, split the pipeline into steps, define the JSON contract, handle errors/retries, cost, and where a human must review. Use when asked "how should we design this", when adding a new AI step, changing the ASR/LLM provider, or integrating the pipeline into the backend. (MeetingOne-specific companion to anthropic-architect.)
---
# Anthropic-style architect (MeetingOne)

Principle (from Anthropic's "Building effective agents"): **start with the simplest thing that works**; add
complexity only when you have measured that it is needed. Use fixed workflows (prompt chaining, routing,
parallelization, evaluator-optimizer) first; use an autonomous agent only when the number of steps truly cannot be predicted.

## Process
1. **Understand the requirement.** Read `meetingone/CLAUDE.md`, `docs/decisions.md`, `docs/ai-pipeline.md`, `docs/api-contract.md`.
   Write down: input, output (which JSON, which format_version), who uses it, limits (localhost, 200 MB, demo time).
2. **Choose a pattern** for each step, with a reason:
   | Step | Suggested pattern |
   |---|---|
   | audio -> transcript | deterministic code + 1 API (ASR/diarization), chunks processed in parallel |
   | transcript -> summary + tasks | 1 LLM call with a JSON schema (prompt chaining if summary/tasks must be split) |
   | check the output | code validator (schema, exact quote, segment exists) — do not use an LLM to grade itself |
   | repair | evaluator-optimizer: validator reports errors -> LLM fixes once -> if still wrong, return Draft + warning |
3. **Contract first, code second.** Every boundary (AI <-> backend <-> frontend) is a JSON schema in `docs/schemas/`.
   Changing a contract = bump `format_version` + update samples + tests + a reviewer's approval (skill `contract-first`).
4. **Errors and reliability.** Timeouts, retry with backoff for 429/503, fallback model, `PipelineError` codes;
   errors must be visible to the user, never silently produce an empty result.
5. **Human-in-the-loop.** Identify the review points (naming speakers, approving tasks). `confidence` is display-only.
6. **Cost and quota.** Estimate tokens per audio minute, cache results by file hash, do not call the API again when only
   the UI changed (skill `cost-aware-llm-pipeline`).
7. **Evaluation.** Define the eval before coding: ground truth `data/scripts/*.tsv`, metrics (task precision/recall,
   correct assignee, correct deadline), acceptance thresholds (skill `eval-harness`).

## Output (a short ADR)
```
# ADR: <name>
Context / constraints
Options (2-3) — pros/cons, cost, risk
Choice: ... because ...
Contract: schema/endpoint changes
Human review points
Eval and acceptance criteria
Decisions the team must make (put in docs/decisions.md as Pxx — proposal only)
```
Do not edit `docs/decisions.md` yourself; hand proposals to Long for approval.
