"""Team roster and mapping of voice-sample names to members (naming rule: N.Nhật vs M.Nhật, never just "Nhật")."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

MEMBERS = ["Long", "N.Nhật", "Truyền", "M.Nhật", "Hân", "Diệu", "Vy"]


def _key(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]", "", s)


_BY_KEY = {_key(m): m for m in MEMBERS}  # long, nnhat, truyen, mnhat, han, dieu, vy


def member_from_name(name: str) -> str:
    """'truyen_01' / 'N.Nhat-2' / 'Diệu' -> canonical display_name. Raises ValueError if unknown or ambiguous."""
    k = re.sub(r"\d+$", "", _key(name))
    if k == "nhat":
        raise ValueError(f"'{name}' is ambiguous: write N.Nhật (e.g. nnhat_01.wav) or M.Nhật (mnhat_01.wav)")
    if k not in _BY_KEY:
        raise ValueError(f"'{name}' does not match any member {MEMBERS}")
    return _BY_KEY[k]


AUDIO_EXT = {".wav", ".mp3", ".m4a", ".webm", ".flac", ".ogg"}


def samples_from_participants(participants: list[dict]) -> dict[str, list[Path]]:
    """[{display_name, aliases, sample_paths}] (backend accounts) -> display_name -> sample files. People without a
    sample are left out (their speakers stay unnamed). Missing files raise ValueError. display_name must be unique."""
    out: dict[str, list[Path]] = {}
    for p in participants:
        name = (p.get("display_name") or "").strip()
        if not name:
            raise ValueError("participant without display_name")
        if name in out:
            raise ValueError(f"display_name '{name}' is used twice")
        files = [Path(f) for f in (p.get("sample_paths") or [])]
        for f in files:
            if not f.is_file():
                raise ValueError(f"voice sample of {name} not found")
        out[name] = files
    return {m: fs for m, fs in out.items() if fs}


def collect_samples(samples_dir: str | Path) -> dict[str, list[Path]]:
    """Layout A: DIR/<member>/*.wav (one folder per person). Layout B: DIR/<member>[_NN].wav. Several clips per person allowed."""
    root = Path(samples_dir)
    out: dict[str, list[Path]] = {}
    for p in sorted(root.iterdir()):
        if p.is_dir():
            member = member_from_name(p.name)
            out.setdefault(member, []).extend(sorted(f for f in p.iterdir() if f.suffix.lower() in AUDIO_EXT))
        elif p.suffix.lower() in AUDIO_EXT:
            out.setdefault(member_from_name(p.stem), []).append(p)
    out = {m: fs for m, fs in out.items() if fs}
    if not out:
        raise ValueError(f"no voice samples found in {root}")
    return out
