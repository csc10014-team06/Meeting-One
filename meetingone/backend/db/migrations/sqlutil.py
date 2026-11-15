"""Run a SQL script statement by statement inside the migration's transaction (triggers contain ';')."""
from __future__ import annotations

import sqlite3


def statements(script: str) -> list[str]:
    out, buf = [], ""
    for line in script.splitlines(keepends=True):
        if not buf and (not line.strip() or line.lstrip().startswith("--")):
            continue
        buf += line
        if sqlite3.complete_statement(buf):
            stmt = buf.strip()
            buf = ""
            if stmt.upper().startswith("PRAGMA"):  # journal_mode cannot change inside a transaction: set per connection
                continue
            out.append(stmt)
    if buf.strip():
        raise ValueError(f"incomplete SQL statement: {buf[:80]!r}")
    return out


def run(op, script: str) -> None:
    conn = op.get_bind()
    for stmt in statements(script):
        conn.exec_driver_sql(stmt)
