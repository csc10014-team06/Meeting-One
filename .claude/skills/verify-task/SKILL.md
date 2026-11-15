---
name: verify-task
description: Verify and report after finishing a MeetingOne task — run the related tests, check the diff, look at the UI if any, list the changed files, untested cases and remaining problems. Use every time you are about to say "done", before committing/opening a PR, or when the user asks "did you test it?".
---
# Verify task — "done" needs evidence

1. `git status` + `git diff --stat` -> the list of changed files. Warn if there are files outside the task scope or sensitive files.
2. Run the related tests, then the whole suite: `cd meetingone && python -m pytest -q` — record the **real summary line**.
3. Lint the changed `.py` files: `ruff check <files>` (if ruff is installed).
4. JSON/schema changed -> `/validate-json`.
5. Team rules: check the diff for Draft-only, evidence, `*_ms`, segment_id, never guessing.
6. UI changed -> open the page, screenshot desktop + mobile (Playwright is available), attach the image file paths.
7. Big/important task -> suggest running the skill `review-pr` (the second Claude) before merging.

Report in exactly the template in `CLAUDE.local.md` section 8. A step that could not be done -> write "not run" + the reason;
never leave it blank and never write "probably fine".
