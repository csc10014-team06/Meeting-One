---
name: prepare-release
description: Prepare a release/demo checklist for MeetingOne (localhost) — tests, eval, contract, demo data, error scenarios, rollback — and stop at the human-approval step. Use before the integration test, a rehearsal, the demo, or when merging a big milestone into main.
argument-hint: "[milestone: integration | rehearsal | demo | vX.Y]"
---
# Prepare release / demo (MeetingOne)

This skill **only prepares and checks**. Merge, tag, push, deleting branches, notifying the team = a real person does it
or approves each step (Long is the PM).

## 1. Code state
- [ ] The release branch is up to date with `origin/main`; no stray commits; `git status` clean.
- [ ] `python -m pytest -q` passes (paste the summary line). No new `ruff check ai` errors.
- [ ] `/validate-json` passes for `data/samples/`.
- [ ] No sensitive file is tracked (run parts 1-2 of the skill `audit-security`).

## 2. AI quality
- [ ] Eval for transcript + tasks on the ground-truth scenario (compare with the last numbers; write them in the report). Evals cost quota -> ask first.
- [ ] The mandatory cases of `meetingone-qa` (NEG, SUG, CHG, NAME, DL, EVD) were checked; failing cases have notes.
- [ ] Model/provider + version recorded (`LLM_MODEL`, fallback) so it can be reproduced.

## 3. Contract and docs
- [ ] `docs/schemas`, `docs/openapi.yaml`, `docs/api-contract.md` match the code; `format_version` is right.
- [ ] README/ai/README have correct run commands; `.env.example` has all new variables (no real values).
- [ ] New decisions are in `docs/decisions.md` (added by the reviewer).

## 4. Demo (D07)
- [ ] The short demo audio is on the demo machine (outside Git) and converted to 16 kHz mono.
- [ ] Precomputed results (if used) are **clearly labelled** as precomputed.
- [ ] 1 real error case is prepared to show the human review step.
- [ ] Plan for API 503/out of quota: fallback model, or labelled precomputed results.
- [ ] Ran the whole flow upload -> transcript -> tasks -> approve on the demo machine; screenshots at desktop + mobile.

## 5. Rollback
Record the last stable commit/tag to return to; the commands to restart backend/frontend; who holds the spare keys.

## Output
A checklist table with pass / fail / skipped (+ reason), evidence (command -> result), the list of release blockers,
and **questions for the approver** ("Agree to merge/tag X?"). Never perform a risky step on your own.
