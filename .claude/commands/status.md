---
description: Quick summary of repo state — branch, changes, recent commits, unfinished work
allowed-tools: Bash(git status:*), Bash(git log:*), Bash(git diff:*), Bash(git branch:*), Bash(git worktree list:*)
---
Run `git status -sb`, `git log --oneline -8`, `git diff --stat`, `git worktree list`.
Answer in <= 10 lines: which branch you are on (warn if it is `main`), uncommitted changed files, whether any sensitive file
(.env, audio, `*/out*/`) is among the changes, open worktrees, and 1 line "what to do next".
