#!/usr/bin/env sh
# Runs a Python hook with whatever Python 3 exists (python3 on Linux/macOS, python or py on Windows).
# If no Python is found the hook is skipped (exit 0) so Claude is never blocked by a missing interpreter.
for p in python3 python py; do
  if "$p" -c "import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)" >/dev/null 2>&1; then
    exec "$p" "$@"
  fi
done
echo "[hook] no Python 3 found, skipping $1" >&2
exit 0
