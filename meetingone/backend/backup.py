"""Backup and restore of the shared server's data (D18). Run from meetingone/ with the server's .env:

    python -m backend.backup                          dated copy into BACKUP_DIR, keep the newest BACKUP_KEEP
    python -m backend.backup --list                   list the copies
    python -m backend.backup --restore <copy> [--to <data dir>] [--force]

The database is copied with SQLite's online backup API (safe while the server runs and writes in WAL mode; a plain
file copy is not). `var/meetings/` and `var/voice/` are copied as files. The database stores absolute file paths,
so a restore into another folder or machine rewrites them to the new data dir.

Restore into a data dir that already has data needs --force; the old data is then MOVED aside to
`<data dir>.before-restore-<time>`, never deleted. Stop the server before restoring."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path

from .settings import ROOT, Settings

STAMP = "%Y-%m-%d_%H%M%S"
FOLDERS = ("meetings", "voice")
DB_NAME = "meetingone.db"
PATH_COLUMNS = (("meetings", "meeting_id", ("audio_path", "playback_path")), ("voice_samples", "sample_id", ("file_path",)))


def db_file(cfg: Settings) -> Path:
    url = cfg.db_url
    if not url.startswith("sqlite:///"):
        raise SystemExit(f"backup only supports SQLite, not {url.split(':', 1)[0]}")
    return Path(url[len("sqlite:///"):])


def backup_root(cfg: Settings, override: str | None = None) -> Path:
    raw = override or os.environ.get("BACKUP_DIR", "").strip() or "backups"
    p = Path(raw)
    return p if p.is_absolute() else ROOT / p


def _counts(db: Path) -> dict:
    con = sqlite3.connect(db)
    try:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "meetings", "tasks")}
    finally:
        con.close()


def copies(root: Path) -> list[Path]:
    out = []
    for p in root.iterdir() if root.is_dir() else []:
        try:
            dt.datetime.strptime(p.name, STAMP)
        except ValueError:
            continue
        if (p / DB_NAME).is_file():
            out.append(p)
    return sorted(out)


def backup(cfg: Settings, root: Path, keep: int = 7) -> Path:
    src_db = db_file(cfg)
    if not src_db.is_file():
        raise SystemExit(f"no database at {src_db}")
    folder = root / dt.datetime.now().strftime(STAMP)
    folder.mkdir(parents=True, exist_ok=False)
    src, dst = sqlite3.connect(src_db), sqlite3.connect(folder / DB_NAME)
    try:
        src.backup(dst)  # consistent snapshot even while the server writes
    finally:
        dst.close()
        src.close()
    for name in FOLDERS:
        if (cfg.data_dir / name).is_dir():
            shutil.copytree(cfg.data_dir / name, folder / name)
    manifest = {"created_at": dt.datetime.now().isoformat(timespec="seconds"), "data_dir": str(cfg.data_dir),
                **_counts(folder / DB_NAME)}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for old in copies(root)[:-keep] if keep > 0 else []:
        shutil.rmtree(old)  # only our own dated copies, oldest first
    return folder


def _rebase(path: str | None, old: str, new: Path) -> str | None:
    if not path:
        return path
    p, o = path.replace("\\", "/"), old.replace("\\", "/").rstrip("/")
    if p.lower().startswith(o.lower() + "/"):
        return str(new / p[len(o) + 1:])
    return path


def restore(copy: Path, to: Path, force: bool = False) -> dict:
    if not (copy / DB_NAME).is_file():
        raise SystemExit(f"{copy} is not a backup (no {DB_NAME})")
    manifest = json.loads((copy / "manifest.json").read_text(encoding="utf-8"))
    moved = None
    if to.exists() and any(to.iterdir()):
        if not force:
            raise SystemExit(f"{to} already has data; stop the server and add --force (the old data is moved aside)")
        moved = to.with_name(f"{to.name}.before-restore-{dt.datetime.now().strftime(STAMP)}")
        to.rename(moved)
    to.mkdir(parents=True, exist_ok=True)
    shutil.copy2(copy / DB_NAME, to / DB_NAME)
    for name in FOLDERS:
        if (copy / name).is_dir():
            shutil.copytree(copy / name, to / name)
    con = sqlite3.connect(to / DB_NAME)
    try:
        for table, key, cols in PATH_COLUMNS:
            rows = con.execute(f"SELECT {key}, {', '.join(cols)} FROM {table}").fetchall()
            for row in rows:
                new = [_rebase(v, manifest["data_dir"], to) for v in row[1:]]
                if new != list(row[1:]):
                    con.execute(f"UPDATE {table} SET {', '.join(c + ' = ?' for c in cols)} WHERE {key} = ?",
                                (*new, row[0]))
        con.commit()
    finally:
        con.close()
    return {"restored_to": str(to), "moved_aside": str(moved) if moved else None, **_counts(to / DB_NAME)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.backup", description="Back up or restore the MeetingOne data")
    ap.add_argument("--dir", help="backup folder (default BACKUP_DIR from .env, else meetingone/backups)")
    ap.add_argument("--keep", type=int, default=None, help="dated copies to keep (default BACKUP_KEEP, else 7)")
    ap.add_argument("--list", action="store_true", help="list the copies")
    ap.add_argument("--restore", metavar="COPY", help="restore this copy (stop the server first)")
    ap.add_argument("--to", help="data dir to restore into (default DATA_DIR from .env)")
    ap.add_argument("--force", action="store_true", help="restore over existing data (moved aside, not deleted)")
    a = ap.parse_args(argv)
    cfg = Settings.from_env()
    root = backup_root(cfg, a.dir)
    if a.list:
        for c in copies(root):
            m = json.loads((c / "manifest.json").read_text(encoding="utf-8"))
            print(f"{c.name}  users={m['users']} meetings={m['meetings']} tasks={m['tasks']}")
        return 0
    if a.restore:
        copy = Path(a.restore)
        copy = copy if copy.is_absolute() or copy.exists() else root / copy
        r = restore(copy, Path(a.to).resolve() if a.to else cfg.data_dir, a.force)
        print(json.dumps(r, indent=2))
        return 0
    keep = a.keep if a.keep is not None else int(os.environ.get("BACKUP_KEEP", "").strip() or 7)
    folder = backup(cfg, root, keep)
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    print(f"backup {folder} (users={m['users']} meetings={m['meetings']} tasks={m['tasks']}); keeping {keep}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
