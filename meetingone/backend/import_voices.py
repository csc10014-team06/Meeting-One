"""Bulk import of voice samples from a folder (D15): the person is read from the file name, so nobody has to record
again in the browser. Voice samples are biometric data: keep the folder outside Git (e.g. data/audio/voices/).

    python -m backend.import_voices data/audio/voices            (from meetingone/, uses DATA_DIR from .env)
    python -m backend.import_voices data/audio/voices --dry-run  (only print who each file belongs to)

File names: <person>[_NN].<ext>, e.g. long_01.mp3, nnhat_01.mp3, mnhat_02.wav, truyen.m4a, or the team handle
(long_th.wav, nhat_npm.wav, nhat_dm.wav, truyen_lp.wav, han_htg.wav, dieu_sp.wav, vy_th.wav). <person> is compared,
ignoring case, accents and punctuation, with each account's display name, nicknames and e-mail name. A name that fits
no account, or more than one (a bare "nhat"), is skipped and reported: nothing is guessed (P02).
All clips of one person are joined into that person's ONE active voice sample (the old one is replaced); together they
must last at least MIN_VOICE_MS (20 s). The people recorded agreed to it when they recorded (consent time = import time)."""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path

from .db import models as m
from .db.session import Database, upgrade
from .services import storage
from .settings import Settings

# Team handles used in file names (CLAUDE.md "Roles"): handle -> e-mail name of the account. A bare "nhat" stays
# ambiguous; "nhat_npm" / "nhat_dm" are not.
TEAM_HANDLES = {"long_th": "long", "nhat_npm": "nnhat", "nhat_dm": "mnhat", "truyen_lp": "truyen", "han_htg": "han",
                "dieu_sp": "dieu", "vy_th": "vy"}

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".webm", ".ogg", ".flac", ".mp4"}
MIN_CLIP_MS = 2_000


def key(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]", "", s)


def _handle_keys() -> dict[str, str]:
    return {key(h): key(local) for h, local in TEAM_HANDLES.items()}


def person_key(stem: str) -> str:
    """'nnhat_01' -> 'nnhat', 'Long-2' -> 'long', 'Diệu' -> 'dieu'."""
    return re.sub(r"\d+$", "", key(re.sub(r"[\s_-]*\d+$", "", stem)))


def user_keys(u: m.User) -> set[str]:
    keys = {key(u.display_name), key(u.email.split("@")[0]), key(u.full_name)}
    keys |= {key(n.nickname) for n in u.nicknames}
    return {k for k in keys if k}


HANDLE_KEYS = _handle_keys()


@dataclass
class Row:
    file: Path
    who: str | None = None
    duration_ms: int = 0
    status: str = ""


@dataclass
class Plan:
    rows: list[Row] = field(default_factory=list)
    by_user: dict[int, list[Row]] = field(default_factory=dict)


def plan(folder: Path, users: list[m.User]) -> Plan:
    index: dict[str, list[m.User]] = {}
    for u in users:
        for k in user_keys(u):
            index.setdefault(k, []).append(u)
    out = Plan()
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT)
    for f in files:
        r = Row(f)
        out.rows.append(r)
        pk = person_key(f.stem)
        pk = HANDLE_KEYS.get(pk, pk)
        hits = {u.user_id: u for u in index.get(pk, [])}
        if not hits:
            near = sorted({u.display_name for k, us in index.items() if pk and pk in k for u in us})
            if len(near) > 1:
                r.status = "skipped: name fits " + " / ".join(near) + " (rename the file)"
            elif near:
                r.status = f"skipped: name fits no account (did you mean {near[0]}?)"
            else:
                r.status = "skipped: name fits no account"
            continue
        if len(hits) > 1:
            r.status = "skipped: name fits " + " / ".join(sorted(u.display_name for u in hits.values()))
            continue
        u = next(iter(hits.values()))
        r.who = u.display_name
        out.by_user.setdefault(u.user_id, []).append(r)
    return out


def join_wavs(parts: list[Path], dst: Path) -> None:
    """Same format (16 kHz mono PCM, from to_wav16k) -> one file, in file-name order."""
    with wave.open(str(dst), "wb") as out:
        for i, part in enumerate(parts):
            with wave.open(str(part), "rb") as w:
                if i == 0:
                    out.setparams(w.getparams())
                out.writeframes(w.readframes(w.getnframes()))


def import_folder(settings: Settings, folder: Path, dry_run: bool = False) -> Plan:
    upgrade(settings.db_url)
    db = Database(settings.db_url)
    try:
        with db.session() as s:
            users = list(s.query(m.User))
            p = plan(folder, users)
            for user_id, rows in p.by_user.items():
                user = s.get(m.User, user_id)
                vdir = storage.voice_dir(settings.data_dir, user_id)
                converted: list[tuple[Row, Path]] = []
                for r in rows:
                    tmp = vdir / f"import-{uuid.uuid4().hex}.wav"
                    try:
                        storage.to_wav16k(r.file, tmp)
                        r.duration_ms = storage.wav_duration_ms(tmp)
                    except Exception as e:  # not audio / corrupt
                        tmp.unlink(missing_ok=True)
                        r.status = f"skipped: cannot read ({str(e)[:80]})"
                        continue
                    if r.duration_ms < MIN_CLIP_MS:
                        tmp.unlink(missing_ok=True)
                        r.status = "skipped: shorter than 2 s"
                        continue
                    converted.append((r, tmp))
                total = sum(r.duration_ms for r, _ in converted)
                if total < settings.min_voice_ms:
                    for r, tmp in converted:
                        tmp.unlink(missing_ok=True)
                        r.status = f"skipped: {r.who} has only {total / 1000:.0f} s in total (need {settings.min_voice_ms // 1000} s)"
                    continue
                if dry_run:
                    for r, tmp in converted:
                        tmp.unlink(missing_ok=True)
                        r.status = "ok (dry run)"
                    continue
                for old in list(user.voice_samples):  # the import replaces this person's sample
                    Path(old.file_path).unlink(missing_ok=True)
                    user.voice_samples.remove(old)
                s.flush()
                v = m.VoiceSample(user_id=user_id, file_path="pending", duration_ms=total, consent_at=m.now_iso(),
                                  is_active=1)
                s.add(v)
                s.flush()
                final = vdir / f"{v.sample_id}.wav"
                join_wavs([tmp for _, tmp in converted], final)
                v.file_path = str(final)
                for r, tmp in converted:
                    tmp.unlink(missing_ok=True)
                    r.status = "imported"
            if dry_run:
                s.rollback()
    finally:
        db.engine.dispose()
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Import voice samples from a folder; the person is read from the file name")
    ap.add_argument("folder", help="folder with long_01.mp3, nnhat_01.mp3, ... (keep it outside Git)")
    ap.add_argument("--dry-run", action="store_true", help="only show who each file belongs to")
    a = ap.parse_args(argv)
    folder = Path(a.folder)
    if not folder.is_dir():
        ap.error(f"{folder} is not a folder")
    p = import_folder(Settings.from_env(), folder, a.dry_run)
    if not p.rows:
        print(f"no audio files in {folder}")
        return 1
    w = max(len(r.file.name) for r in p.rows)
    for r in p.rows:
        dur = f"{r.duration_ms / 1000:5.1f} s" if r.duration_ms else "      -"
        print(f"{r.file.name:<{w}}  {r.who or '?':<8}  {dur}  {r.status}")
    ok = sum(1 for r in p.rows if r.status.startswith(("imported", "ok")))
    print(f"{ok} of {len(p.rows)} file(s) {'would be imported' if a.dry_run else 'imported'}; "
          f"{len({r.who for r in p.rows if r.status.startswith(('imported', 'ok'))})} person(s) now have a voice sample")
    return 0 if ok else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Vietnamese names on a Windows console
    raise SystemExit(main())
