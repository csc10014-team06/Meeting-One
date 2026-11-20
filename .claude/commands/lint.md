---
description: Lint Python code (ruff) for changed files or a given path
argument-hint: "[path]  (default: .py files changed vs main)"
allowed-tools: Bash(ruff check:*), Bash(git diff:*), Bash(cd:*)
---
In `meetingone/`:
- If `$ARGUMENTS` is given: `ruff check $ARGUMENTS`.
- Otherwise: get the changed `.py` files (`git diff --name-only origin/main...HEAD -- '*.py'` + uncommitted) and run `ruff check <files>`.
If ruff is not installed: say so and suggest `python -m pip install ruff`. Only report errors, grouped by file; do **not** run
`--fix` and do **not** format the whole repo. Ask before changing anything.
