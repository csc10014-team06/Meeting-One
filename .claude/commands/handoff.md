---
description: Summarize the context for a handoff before switching session / compacting
---
Write the handoff (English, short, only verified facts) and save it to `.claude/handoff/<YYYY-MM-DD>-<branch>.md`
(a git-ignored folder), and also print it:
```
# Handoff — <branch> — <date>
## Goal in progress
## Decisions made (who decided, why)
## Files changed (path — what changed)
## Tests run (command -> real result)
## Remaining bugs / risks
## Next steps (in order)
## Open questions waiting for an answer
```
Take the data from `git status`, `git diff --stat`, `git log` and the conversation. Do not invent test results.
The new session starts with: "Read `.claude/handoff/<file>` and continue".
