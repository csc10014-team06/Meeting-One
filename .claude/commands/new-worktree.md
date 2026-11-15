---
description: Create a git worktree + its own branch for a parallel task
argument-hint: "<task-name>"
allowed-tools: Bash(git worktree:*), Bash(git branch:*), Bash(git fetch:*)
---
Create an isolated workspace for the task `$ARGUMENTS`:
1. Ask for the owner's name if unknown (branch looks like `<name>/<task>`, e.g. `long/upload-api`).
2. `git fetch origin main` then `git worktree add .worktrees/$ARGUMENTS -b <name>/$ARGUMENTS origin/main`
   (`.worktrees/` is git-ignored).
3. Remind the user: copy `meetingone/.env` into the worktree by hand if needed (Claude does not read .env), create a separate
   venv, open a new Claude in that folder. One worktree = one agent = one PR.
4. List `git worktree list`. Clean up when done: `git worktree remove .worktrees/$ARGUMENTS` (ask first).
