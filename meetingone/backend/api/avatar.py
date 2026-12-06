"""Profile pictures: PUT/DELETE /me/avatar for your own, GET /avatars/{file} for anyone signed in.

The browser crops and shrinks the picture before upload; the server only accepts small PNG / JPEG / WebP files whose
first bytes match, stores them under a random name and serves them with nosniff (never SVG: it can carry scripts)."""
from __future__ import annotations

import re
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..db import models as m
from ..services import quota
from ..settings import Settings
from . import serialize
from .deps import current_user, db, settings
from .errors import ApiError, invalid, not_found

router = APIRouter(tags=["Users"])

MAX_BYTES = 2 * 1024 * 1024
KINDS = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
NAME = re.compile(r"^u\d+-[A-Za-z0-9_-]{8,40}\.(png|jpg|webp)$")


def _kind(head: bytes) -> str | None:
    """The picture's real type from its first bytes (the client's name and content type are not trusted)."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


def avatar_dir(cfg: Settings) -> Path:
    return cfg.data_dir / "avatars"


def _remove(cfg: Settings, name: str | None) -> None:
    if name and NAME.match(name):
        (avatar_dir(cfg) / name).unlink(missing_ok=True)


@router.put("/me/avatar")
def set_avatar(file: UploadFile = File(...), s: Session = Depends(db), user: m.User = Depends(current_user),
               cfg: Settings = Depends(settings)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ApiError(413, "file_too_large", "the picture is larger than 2 MB", {"max_mb": 2})
    if not data:
        raise invalid("the picture is empty", {"field": "file"})
    ext = _kind(data[:16])
    if ext is None:
        raise ApiError(415, "unsupported_media_type", "the picture must be PNG, JPEG or WebP",
                       {"allowed": sorted(KINDS)})
    quota.check_disk(cfg)
    folder = avatar_dir(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"u{user.user_id}-{secrets.token_urlsafe(12)}{ext}"
    (folder / name).write_bytes(data)
    old, user.avatar_file = user.avatar_file, name
    try:
        s.commit()
    except BaseException:
        (folder / name).unlink(missing_ok=True)
        raise
    _remove(cfg, old)
    return serialize.user(user)


@router.delete("/me/avatar")
def delete_avatar(s: Session = Depends(db), user: m.User = Depends(current_user), cfg: Settings = Depends(settings)):
    old, user.avatar_file = user.avatar_file, None
    s.commit()
    _remove(cfg, old)
    return serialize.user(user)


@router.get("/avatars/{name}")
def get_avatar(name: str, _: m.User = Depends(current_user), cfg: Settings = Depends(settings)):
    path = avatar_dir(cfg) / name
    if not NAME.match(name) or not path.is_file():
        raise not_found("avatar")
    return FileResponse(path, media_type=KINDS[path.suffix],
                        headers={"Cache-Control": "private, max-age=31536000, immutable",
                                 "X-Content-Type-Options": "nosniff"})
