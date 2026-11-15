"""Response bodies (plain dicts in the shapes of docs/openapi.yaml)."""
from __future__ import annotations

from ..db import models as m


def user(u: m.User) -> dict:
    return {"user_id": u.user_id, "email": u.email, "full_name": u.full_name, "display_name": u.display_name,
            "nicknames": [n.nickname for n in u.nicknames], "has_voice_sample": u.active_sample is not None,
            "created_at": u.created_at}


def user_brief(u: m.User) -> dict:
    return {"user_id": u.user_id, "display_name": u.display_name, "full_name": u.full_name, "email": u.email,
            "has_voice_sample": u.active_sample is not None}


def voice_sample(v: m.VoiceSample) -> dict:
    return {"sample_id": v.sample_id, "duration_ms": v.duration_ms, "consent_at": v.consent_at,
            "created_at": v.created_at}
