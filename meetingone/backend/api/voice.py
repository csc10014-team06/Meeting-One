"""/me/voice-sample: biometric data (D11). Explicit consent, owner-only playback, delete removes the file."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from ..db import models as m
from ..services import quota, storage
from ..settings import Settings
from . import serialize
from .deps import current_user, db, settings
from .errors import invalid, not_found

router = APIRouter(tags=["Voice"])


def _drop(user: m.User, v: m.VoiceSample) -> None:
    Path(v.file_path).unlink(missing_ok=True)
    user.voice_samples.remove(v)  # delete-orphan removes the row


@router.get("/me/voice-sample")
def get_sample(user: m.User = Depends(current_user)):
    v = user.active_sample
    if v is None:
        raise not_found("voice sample")
    return serialize.voice_sample(v)


@router.post("/me/voice-sample", status_code=201)
def upload_sample(file: UploadFile = File(...), consent: bool = Form(False), s: Session = Depends(db),
                  user: m.User = Depends(current_user), cfg: Settings = Depends(settings)):
    if not consent:
        raise invalid("consent is required to store a voice sample", {"field": "consent"})
    ext = storage.extension(file, storage.VOICE_EXT)
    quota.check_disk(cfg)
    folder = storage.voice_dir(cfg.data_dir, user.user_id)
    tmp_src = folder / f"upload-{uuid.uuid4().hex}{ext}"
    tmp_wav = folder / f"tmp-{uuid.uuid4().hex}.wav"
    try:
        storage.save_upload(file, tmp_src, 50)
        try:
            storage.to_wav16k(tmp_src, tmp_wav, cfg.max_voice_sec or None)
        except Exception as e:
            raise invalid("cannot read this recording", {"reason": str(e)[:200]}) from e
        dur = storage.wav_duration_ms(tmp_wav)
        if cfg.max_voice_sec and dur > cfg.max_voice_sec * 1000:  # shared server (D18): no hour-long "samples"
            raise invalid(f"voice sample is too long; record at most {cfg.max_voice_sec} s",
                          {"duration_ms": dur, "max_ms": cfg.max_voice_sec * 1000})
        if dur < cfg.min_voice_ms:
            raise invalid(f"voice sample is too short ({dur / 1000:.0f} s); record at least "
                          f"{cfg.min_voice_ms // 1000} s", {"duration_ms": dur, "min_ms": cfg.min_voice_ms})
        for old in list(user.voice_samples):  # replaces the active one; old files are not kept
            _drop(user, old)
        s.flush()
        v = m.VoiceSample(user_id=user.user_id, file_path="pending", duration_ms=dur, consent_at=m.now_iso())
        s.add(v)
        s.flush()
        final = folder / f"{v.sample_id}.wav"
        tmp_wav.replace(final)
        v.file_path = str(final)
        s.flush()
        s.refresh(user)
        return serialize.voice_sample(v)
    finally:
        tmp_src.unlink(missing_ok=True)
        tmp_wav.unlink(missing_ok=True)


@router.delete("/me/voice-sample", status_code=204)
def delete_sample(s: Session = Depends(db), user: m.User = Depends(current_user)):
    if not user.voice_samples:
        raise not_found("voice sample")
    for v in list(user.voice_samples):
        _drop(user, v)
    return Response(status_code=204)


@router.get("/me/voice-sample/audio")
def sample_audio(user: m.User = Depends(current_user)):
    v = user.active_sample
    if v is None or not Path(v.file_path).exists():
        raise not_found("voice sample")
    return FileResponse(v.file_path, media_type="audio/wav", headers={"Cache-Control": "no-store"})
