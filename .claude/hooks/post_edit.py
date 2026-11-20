"""PostToolUse hook for Edit/Write/MultiEdit.

- *.py  : ruff check (lint) on the edited file only; problems are fed back to Claude (exit 2).
- *.transcript.json / *.tasks.json : validate against docs/schemas (needs jsonschema).
Never formats the whole repo. Skips silently when a tool is missing.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def project_root(p: Path) -> Path | None:
    for d in [p, *p.parents]:
        if (d / "pyproject.toml").exists() and (d / "ai").is_dir():
            return d
    return None


def lint_py(path: Path) -> str:
    ruff = shutil.which("ruff")
    if not ruff:
        return ""
    r = subprocess.run([ruff, "check", "--quiet", "--select", "E9,F", "--output-format", "concise", str(path)],
                       capture_output=True, text=True, timeout=60)
    return r.stdout.strip() if r.returncode else ""


def validate_json(path: Path) -> str:
    name = path.name
    kind = "transcript" if name.endswith(".transcript.json") else "tasks" if name.endswith(".tasks.json") else None
    if not kind or "legacy" in path.parts:
        return ""
    root = project_root(path.parent)
    schema_path = root / "docs" / "schemas" / f"{kind}.schema.json" if root else None
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return ""
    if not schema_path or not schema_path.exists():
        return ""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        errs = sorted(jsonschema.validators.validator_for(schema)(schema).iter_errors(doc), key=lambda e: list(e.path))
    except Exception as e:  # invalid JSON etc.
        return f"{path.name}: {e}"
    return "\n".join(f"{path.name}: /{'/'.join(map(str, e.path))}: {e.message}" for e in errs[:10])


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    fp = (data.get("tool_input") or {}).get("file_path")
    if not fp:
        sys.exit(0)
    path = Path(fp)
    if not path.exists():
        sys.exit(0)
    msg = ""
    try:
        if path.suffix == ".py":
            msg = lint_py(path)
        elif path.suffix == ".json":
            msg = validate_json(path)
    except Exception:
        sys.exit(0)
    if msg:
        print(f"[MeetingOne hook] Fix before continuing:\n{msg}", file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
