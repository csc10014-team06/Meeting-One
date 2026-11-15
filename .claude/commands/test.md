---
description: Run MeetingOne's offline tests (all or part) and report the real result
argument-hint: "[ai/llm | ai/speech | ai/tests | path::test_name]"
allowed-tools: Bash(python -m pytest:*), Bash(python3 -m pytest:*), Bash(cd:*)
---
Run in `meetingone/`: `python -m pytest -q $ARGUMENTS` (if `python` has no pytest, try `python3 -m pytest`).
Do not call real APIs; no key needed. Report:
- The command run and the summary line (`N passed, M failed`).
- For every failing test: its name, the 3-5 key error lines, the likely cause. **Do not fix anything** unless asked.
- If it cannot run (missing venv/package): say so and suggest `python -m pip install -e ".[dev]"`.
