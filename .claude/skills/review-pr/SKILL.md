---
name: review-pr
description: Independently review a MeetingOne PR/branch like a staff engineer — logic, security, untested cases, complexity, hidden impact — using clean-context subagents, then merge the results into one graded report. Use for "review PR", "review this branch", before merging, or to have a second Claude check what the first Claude did.
argument-hint: "[PR number | branch | (empty = current branch vs main)]"
---
# Review PR (the second Claude)

Goal: a fresh viewpoint that is not used to the code that was just written. The reviewer **does not fix code**, it only reports.

## Steps
1. Find the diff: PR `$ARGUMENTS` (GitHub MCP `pull_request_read`) or `git diff origin/main...<branch>`.
   Check the merge-base connection before diffing. List the changed files + the PR's purpose.
2. Call these subagents **in parallel** (each with a fresh context, give only the diff + PR purpose, not the author's reasoning):
   - `code-reviewer` — logic, edge cases, complexity
   - `python-reviewer` (if there are `.py` files) · `security-reviewer` (upload, API, secrets, LLM output, paths)
   - `silent-failure-hunter` — swallowed errors, wrong fallbacks
   - `test-runner` — run the tests, find untested cases
3. Check the team rules (CRITICAL if broken): Draft-only, confidence never auto-approves, `*_ms`, stable segment_id,
   evidence required + verbatim quote, never guess assignee/deadline, negation & final decision, secrets/audio never in
   Git, a changed contract (`docs/schemas`, `openapi.yaml`) needs a version bump + samples + tests.
4. **Verify** every finding before reporting: read the real code line, describe input -> wrong result. Drop findings you cannot prove.
5. Merge the results.

## Output
```
## Review: <PR/branch> — Verdict: APPROVE | REQUEST CHANGES | COMMENT
2-3 line summary
### Critical / High / Medium / Low
- file:line — problem — failure scenario — suggested fix
### Untested cases
### Hidden impact (contract, performance, API cost, old data)
### Tests run (command -> result)
```
Post comments on GitHub only when the user asks; never approve or merge.
