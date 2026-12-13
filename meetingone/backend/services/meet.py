"""Create Google Meet spaces via the Meet REST API (no Calendar event)."""
from __future__ import annotations

import re

import requests

from ..settings import Settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
SPACES_URL = "https://meet.googleapis.com/v2/spaces"
TIMEOUT_S = 10
MEET_URL_RE = re.compile(r"^https://meet\.google\.com/[A-Za-z0-9/_-]+(?:\?[^\s\"']*)?$")


class MeetError(Exception):
    """Short, secret-free error raised when creating a Google Meet link fails."""


def is_valid_url(url: str) -> bool:
    return bool(MEET_URL_RE.fullmatch(url))


def _post(step: str, url: str, **kwargs) -> dict:
    try:
        resp = requests.post(url, timeout=TIMEOUT_S, **kwargs)
    except requests.RequestException as exc:
        raise MeetError(f"{step} step: {type(exc).__name__}") from None
    if resp.status_code != 200:
        raise MeetError(f"{step} step: HTTP {resp.status_code}")
    try:
        data = resp.json()
    except (ValueError, TypeError):
        raise MeetError(f"{step} step: invalid JSON") from None
    if not isinstance(data, dict):
        raise MeetError(f"{step} step: invalid JSON")
    return data


def create_link(cfg: Settings) -> str:
    """Exchange the OAuth refresh token and create an OPEN Google Meet space."""
    if not cfg.meet_on:
        raise MeetError("Meet is not configured")
    token_data = _post(
        "token",
        TOKEN_URL,
        data={
            "client_id": cfg.google_client_id,
            "client_secret": cfg.google_client_secret,
            "refresh_token": cfg.google_refresh_token,
            "grant_type": "refresh_token",
        },
    )
    access_token = token_data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise MeetError("token step: missing access_token")

    space_data = _post(
        "space",
        SPACES_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        # OPEN because the shared account that owns the link is not in the call to let people in
        json={"config": {"accessType": "OPEN"}},
    )
    uri = space_data.get("meetingUri")
    if not isinstance(uri, str) or not is_valid_url(uri):
        raise MeetError("space step: invalid meetingUri")
    return uri
