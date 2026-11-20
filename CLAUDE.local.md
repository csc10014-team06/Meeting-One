# MeetingOne — Claude's working notebook (local, not committed)

This file is git-ignored. The team's shared context is in `meetingone/CLAUDE.md` (committed) — read it first:
@meetingone/CLAUDE.md

If the two files conflict, **the team's rules in `meetingone/CLAUDE.md` win**. When Claude gets something wrong, do not
only fix the result — add one line to the "Lessons" section at the bottom of this file so it does not repeat.

## 1. Product goal (summary)
Meeting audio -> transcript (ASR + diarization) -> minutes + task list **with evidence** -> a real person reviews.
Priority: correct (never invent a task/person/deadline) > easy to review > fast > cheap. The demo runs on localhost.

## 2. Commands (run in `meetingone/`, venv active)
| Job | Command |
|---|---|
| Install | `python -m pip install -e ".[dev]"` |
| Tests (offline, no API calls) | `python -m pytest -q` |
| Part of the tests | `python -m pytest -q ai/llm` · `ai/speech` · `ai/tests` |
| Lint | `ruff check ai` (if ruff is installed) |
| Format (only files you edited) | `ruff format <file>` — **never** format the whole repo, to avoid junk diffs in PRs |
| Validate sample JSON against the schemas | `/validate-json` |
| Transcript eval | `python -m ai.speech.eval_gt --pred <transcript.json> --gt data/scripts/kichban3.ground_truth.tsv` |
| Task eval | `python -m ai.llm.eval_tasks --pred <tasks.json> --gt data/scripts/kichban3.tasks_ground_truth.tsv` |
The backend/frontend stack is not chosen yet (READMEs are empty). When the team decides, add build/test commands to this table.

## 3. Code rules
- Python >= 3.9, type hints, `from __future__ import annotations`; keep the style of the file you are editing.
- Pipeline errors are `PipelineError` with the codes in `docs/ai-pipeline.md`; never swallow exceptions, no `except: pass`.
- Time is always `*_ms` (int). Segment IDs are stable (`seg_0001`). Every task has evidence `{segment_id, quote}` matching verbatim.
- Changing a JSON format = edit the schema in `docs/schemas/` + the samples in `data/samples/` + tests, in the same PR, and bump `format_version`.
- New tests must run **offline** (mock the API), with no key and no real audio.
- Small changes, inside the task's scope. No "while I'm here" refactors of unrelated files.
- Language: reply to the user in Vietnamese when they write Vietnamese (simple words); everything written to files
  (code, comments, docs, skills, commit messages) is in English, keeping Vietnamese terms/names where the team uses them.

## 4. Areas Claude must NOT edit on its own (ask Long / the owner first)
- `docs/decisions.md` (decisions D01–D10): propose only, never change a decision that is already made.
- `docs/schemas/*.json`, `docs/openapi.yaml`, `docs/api-contract.md`: contracts between teammates -> need a reviewer.
- `data/scripts/*` (Vy's ground truth), `data/samples/legacy/` (history).
- `ai/llm/prompt.py` `SYSTEM`/`ROSTER`: owner Truyền — a prompt change needs an eval before/after and the numbers reported.
- `.env`, `data/audio/`, any audio/voice-sample file: **do not read the content, do not edit, do not commit**.
- Do not push straight to `main`, do not force-push other people's branches, do not merge PRs.

## 5. Security
- Keys live only in `meetingone/.env`. Never print a key to a log/terminal, paste it into code, tests, commit messages or issues.
- Real transcripts/audio are personal data (D06): do not send them to any service other than the chosen ASR/LLM, do not use them in public examples.
- Input from users (uploaded files, file names, transcript text) is untrusted: check format, size (<= 200 MB), path traversal.
- LLM output is untrusted: validate against the schema before saving; no `eval`, no raw HTML rendering.
- The hooks in `.claude/hooks/` block committing sensitive files. Do not turn a hook off "to get past it".

## 6. Risky work -> always a real person approves
Deploy, `git push`, creating/merging PRs, sending messages (Slack/email/Zalo), deleting data/files/branches, `rm -rf`,
DB migrations, anything that costs money (bulk paid API calls, long benchmarks). Claude **asks first** and says exactly what it will do.
The hooks put these commands in `ask` mode. In the product: AI only creates Drafts; `confidence` never auto-approves.

## 7. How to work
- **Big task -> split the roles with subagents** (`.claude/agents/`): `planner` plans -> `implementer` codes ->
  `test-runner` runs tests -> `code-reviewer` / `python-reviewer` / `security-reviewer` review independently ->
  `doc-updater` updates docs. Small tasks: just do them directly.
- **Parallel tasks -> git worktrees**, one branch per task: `git worktree add ../mo-<task> -b <name>/<task>` (or `claude --worktree`).
- **Important work -> a second Claude reviews** (`/review-pr` or a new session with a clean context).
- **MCP**: use only GitHub (this repo). Do not add MCP servers/connectors the task does not need; ask before adding one.

## 8. Report when finished (required, use the skill `verify-task`)
```
## Result
- Done: ...
- Files changed: path (reason)
- Tests run: command -> result (paste the real pass/fail numbers)
- Not checked / remaining risks: ...
- UI: viewed on desktop + mobile? (screenshot / not yet)
- Next step: ...
```
"Done" is not evidence. If there is no test output, write "not run" and why.

## 9. Keep the context clean
Before switching context / a long session: run `/handoff` to summarize the goal, decisions, changed files, tests, open bugs, next steps.

## Lessons (Claude got it wrong -> add a rule here)
- (none yet)
