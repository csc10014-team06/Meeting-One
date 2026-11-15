"""PreToolUse hook for Read/Edit/Write/MultiEdit: protect secrets, private audio and team contracts."""
from __future__ import annotations

import json
import re
import sys

SECRET = re.compile(r"(^|/)\.env($|\.(?!example$)[^/]*$)|\.(pem|key)$", re.I)
PRIVATE = re.compile(r"\.(wav|mp3|m4a|webm|flac|ogg)$|(^|/)(data/audio|voice_samples|samples_private)/(?!README\.md$)", re.I)
# Shared contracts / decisions: editing needs a human OK (CLAUDE.local.md section 4).
PROTECTED = re.compile(
    r"(^|/)docs/(decisions\.md|schemas/[^/]+\.json|openapi\.yaml|api-contract\.md)$"
    r"|(^|/)data/scripts/|(^|/)data/samples/legacy/|(^|/)ai/llm/prompt\.py$|(^|/)meetingone/CLAUDE\.md$", re.I)


def out(kind: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": kind, "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    tool = data.get("tool_name", "")
    path = str((data.get("tool_input") or {}).get("file_path", "")).replace("\\", "/")
    if not path:
        sys.exit(0)
    if SECRET.search(path):
        out("deny", "[MeetingOne guard] .env/key files hold secrets: Claude does not read or edit them. Edit by hand; the template is .env.example.")
    if PRIVATE.search(path):
        out("deny", "[MeetingOne guard] Audio/voice samples are personal data (D06): Claude does not read or edit them.")
    if tool != "Read" and PROTECTED.search(path):
        out("ask", "[MeetingOne guard] Shared team contract/decision file — a human must approve before it is edited.")
    sys.exit(0)


if __name__ == "__main__":
    main()
