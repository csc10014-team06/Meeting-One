"""PreToolUse hook for Bash.

- deny: commits/stages of secrets or audio, push to main, force push, disabling hooks.
- ask (human approval): push, PR merge, deploy, deletes, DB migrations, messaging, paid batch runs.
Exit 0 always; the decision is returned as JSON (permissionDecision).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

SENSITIVE = re.compile(
    r"(^|/)\.env($|\.(?!example$)[^/]*$)|\.(pem|key|wav|mp3|m4a|webm|flac|ogg|sqlite3?|db)$"
    r"|(^|/)(data/audio|voice_samples|samples_private)/(?!README\.md$)|(^|/)ai/(speech/|llm/)?out[^/]*/",
    re.IGNORECASE,
)

DENY = [
    (r"\bgit\s+push\b.*\s(--force|-f)\b(?!-with-lease)", "Force push is not allowed (use --force-with-lease on your own branch, and ask a reviewer)."),
    (r"\bgit\s+push\b[^|;&]*[\s:](main|master)(\s|$|[;&|])", "Do not push straight to main (rule 9). Push your own branch and open a PR."),
    (r"--no-verify\b", "Do not skip git hooks (--no-verify)."),
    (r"\bgit\s+add\b[^|;&]*(\s-f\b|--force)", "git add -f can put git-ignored files (audio, .env) into Git."),
    (r"\b(cat|head|tail|less|more|bat|grep|sed|awk|type)\b[^|;&]*(^|[\s/])\.env\b(?!\.example)", "Do not print .env content (it holds API keys)."),
]

ASK = [
    (r"\bgit\s+push\b", "git push sends code to GitHub"),
    (r"\bgh\s+pr\s+(merge|create|close)\b", "a PR operation"),
    (r"\bgit\s+(branch\s+-D|reset\s+--hard|clean\s+-[a-z]*f|checkout\s+--\s|restore\s+(?!--staged\b))", "may lose uncommitted work"),
    (r"\bgit\s+push\b.*--delete|\bgit\s+push\b[^|;&]*\s:\S", "deletes a remote branch"),
    (r"\brm\s+(-[a-zA-Z]*[rf]|--recursive|--force)", "deletes files/folders"),
    (r"(?-i:\b(DROP|TRUNCATE|DELETE\s+FROM)\b)", "deletes database data"),
    (r"\b(alembic\s+(upgrade|downgrade)|migrate\b|prisma\s+migrate)", "database migration"),
    (r"(^|[;&|(]\s*)(vercel|netlify|flyctl|fly|heroku|railway|firebase\s+deploy)\b|\b(npm|yarn|pnpm)\s+run\s+deploy\b|\bdocker\s+push\b|\bkubectl\s+(apply|delete)\b", "deploy"),
    (r"hooks\.slack\.com|api\.telegram\.org|sendmail|smtp|discord(app)?\.com/api/webhooks", "sends a message/email"),
    (r"\bai\.(speech\.run_test|llm\.run_extract|pipeline)\b|\bmeetingone-ai\b", "calls a paid API (ASR/LLM): costs money/quota"),
    (r"\bpip\s+install\s+(?!-e\s|--editable\s|-r\s)", "installs a new package (check the name, avoid typo-squatting)"),
]


def staged_files(cmd: str) -> list[str]:
    """Files that would end up in a commit made by this command."""
    files: list[str] = []
    try:
        out = subprocess.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True, timeout=10)
        files += out.stdout.split()
        if re.search(r"\bgit\s+commit\b[^|;&]*\s-[a-zA-Z]*a", cmd):  # commit -a / -am also takes tracked changes
            out = subprocess.run(["git", "diff", "--name-only"], capture_output=True, text=True, timeout=10)
            files += out.stdout.split()
    except Exception:
        pass
    m = re.search(r"\bgit\s+add\s+([^|;&]+)", cmd)
    if m:
        files += [a for a in m.group(1).split() if not a.startswith("-")]
    return files


def decide(kind: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": kind, "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    cmd = (data.get("tool_input") or {}).get("command", "") or ""
    # Heredoc bodies are file content, not commands: drop them so text like "--no-verify" in docs is not matched.
    cmd = re.sub(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2\s*(\n|$)", "<<HEREDOC\n", cmd, flags=re.S)

    for pat, why in DENY:
        if re.search(pat, cmd, re.IGNORECASE):
            decide("deny", f"[MeetingOne guard] {why}")

    if re.search(r"\bgit\s+(add|commit)\b", cmd):
        bad = sorted({f for f in staged_files(cmd) if SENSITIVE.search(f.replace("\\", "/"))})
        if bad:
            decide("deny", "[MeetingOne guard] Sensitive files (secrets/audio/real outputs) are about to enter Git: "
                   + ", ".join(bad[:10]) + ". Unstage with: git restore --staged <file> (rule 8, D06).")

    for pat, why in ASK:
        if re.search(pat, cmd, re.IGNORECASE):
            decide("ask", f"[MeetingOne guard] Human approval needed: {why}.")
    sys.exit(0)


if __name__ == "__main__":
    main()
