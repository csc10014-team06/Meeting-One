# Claude Code setup — MeetingOne (local, git-ignored)

Open Claude Code at the **repo root** (`Meeting-One/`), not inside `meetingone/`, so the settings + hooks are loaded.

| Part | Where | How to use |
|---|---|---|
| Working notebook | `../CLAUDE.local.md` (imports the team's `meetingone/CLAUDE.md`) | loaded automatically |
| Commands (quick jobs) | `commands/` | `/test` `/lint` `/status` `/validate-json` `/handoff` `/new-worktree` |
| Your original skills (from `D:\prompt-engineer`, unchanged) | `skills/anthropic-architect`, `anthropic-prompt-engineer`, `frontend-designer`, `qa-test-planner`, `technical-launch-planner` | activate by description |
| MeetingOne-tailored versions of them | `skills/meetingone-architect`, `meetingone-prompt-engineer`, `meetingone-frontend`, `meetingone-qa` | activate by description |
| Workflow skills | `skills/review-pr`, `audit-security`, `prepare-release`, `verify-task` | `/review-pr 12` … or automatic |
| Skills from ECC (MIT, `skills/ECC-LICENSE.txt`) | `python-patterns`, `python-testing`, `verification-loop`, `security-review`, `cost-aware-llm-pipeline`, `ai-regression-testing`, `eval-harness`, `api-design`, `contract-first`, `regex-vs-llm-structured-text`, `frontend-a11y`, `e2e-testing` | activate by description |
| Subagents (role split) | `agents/` | planner -> implementer -> test-runner -> code-reviewer / python-reviewer / security-reviewer / silent-failure-hunter -> doc-updater |
| Hooks | `hooks/` + `settings.json` | run automatically |

Every skill is its own folder containing its own `SKILL.md`.

## Hooks
- `guard_bash.py` (before every Bash command): **blocks** pushing straight to main, force push, skipping git hooks, `git add -f`,
  reading `.env`, committing secret/audio/real-output files. **Asks a human** before: push, PR create/merge, deleting files,
  reset/clean, DB migrate/delete, deploy, sending messages, paid ASR/LLM API calls, installing a new package.
  Heredoc bodies (`<<EOF ... EOF`) are not scanned.
- `guard_files.py` (before Read/Edit/Write): blocks reading/editing `.env`, keys, audio; asks before editing decisions/schemas/
  openapi/api-contract/ground truth/`prompt.py`/`meetingone/CLAUDE.md`.
- `post_edit.py` (after Edit/Write): `ruff check --select E9,F` on the edited `.py` file; validates `*.transcript.json` /
  `*.tasks.json` against `docs/schemas`. Problems are fed back to Claude to fix.
- Needs Python 3 on PATH (`python3`, `python` or `py`). If missing, the hook is skipped and Claude is not blocked.
  Install `ruff` and `jsonschema` (`pip install ruff jsonschema`) so the hooks work fully.

## Note on the original skills
The five original `SKILL.md` files were uploaded as single files. They mention helper `scripts/` and `references/` folders
(e.g. `scripts/generate_component.sh`, `references/core_techniques.md`) that were not part of the upload, so those
paths do not exist. Copy those folders next to each `SKILL.md` from `D:\prompt-engineer` if you want them:
```
Copy-Item -Recurse -Force D:\prompt-engineer\anthropic-architect\* .claude\skills\anthropic-architect\
```

## Updating rules
Claude got it wrong -> add one line to "Lessons" in `CLAUDE.local.md`. A rule for the whole team -> propose a change to
`meetingone/CLAUDE.md` through a PR.
