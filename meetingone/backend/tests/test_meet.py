"""Google Meet link creation (D20): OAuth + spaces API, error hygiene, admin meet-test."""
from __future__ import annotations

import io
from dataclasses import replace

import pytest
import requests

from backend import admin
from backend.services import meet
from backend.settings import Settings


class _FakeResponse:
    def __init__(self, status_code: int, body=None, json_exc: Exception | None = None, text: str = ""):
        self.status_code = status_code
        self._body = body
        self._json_exc = json_exc
        self.text = text

    def json(self):
        if self._json_exc is not None:
            raise self._json_exc
        return self._body


def _meet_cfg(settings: Settings, **overrides) -> Settings:
    base = dict(
        google_client_id="client-id-abc",
        google_client_secret="super-client-secret-xyz",
        google_refresh_token="super-refresh-token-123",
    )
    base.update(overrides)
    return replace(settings, **base)


def test_create_link_happy_path(settings, monkeypatch):
    cfg = _meet_cfg(settings)
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            return _FakeResponse(200, {"access_token": "fresh-access-token-999"})
        return _FakeResponse(200, {"meetingUri": "https://meet.google.com/abc-defg-hij"})

    monkeypatch.setattr(meet.requests, "post", fake_post)
    link = meet.create_link(cfg)
    assert link == "https://meet.google.com/abc-defg-hij"
    assert len(calls) == 2

    url1, kw1 = calls[0]
    assert url1 == "https://oauth2.googleapis.com/token"
    assert kw1["timeout"] == 10
    assert "scope" not in kw1["data"]
    assert kw1["data"] == {
        "client_id": "client-id-abc",
        "client_secret": "super-client-secret-xyz",
        "refresh_token": "super-refresh-token-123",
        "grant_type": "refresh_token",
    }

    url2, kw2 = calls[1]
    assert url2 == "https://meet.googleapis.com/v2/spaces"
    assert kw2["timeout"] == 10
    assert kw2["headers"] == {"Authorization": "Bearer fresh-access-token-999"}
    assert kw2["json"] == {"config": {"accessType": "OPEN"}}


@pytest.mark.parametrize(
    "step1,step2,expected_step",
    [
        (_FakeResponse(400, {"error": "invalid_grant secret-body-leak"}), None, "token step: HTTP 400"),
        (_FakeResponse(401, {"error": "unauthorized secret-body-leak"}), None, "token step: HTTP 401"),
        (_FakeResponse(200, json_exc=ValueError("bad json secret-body-leak")), None, "token step: invalid JSON"),
        (_FakeResponse(200, {"access_token": ""}), None, "token step: missing access_token"),
        (_FakeResponse(200, {"access_token": "tok-secret"}), _FakeResponse(403, {"error": "forbidden-body"}), "space step: HTTP 403"),
        (_FakeResponse(200, {"access_token": "tok-secret"}), _FakeResponse(200, json_exc=ValueError("bad")), "space step: invalid JSON"),
        (_FakeResponse(200, {"access_token": "tok-secret"}), _FakeResponse(200, {"meetingUri": "https://evil.com/abc"}), "space step: invalid meetingUri"),
        (_FakeResponse(200, {"access_token": "tok-secret"}), _FakeResponse(200, {"meetingUri": "http://meet.google.com/abc"}), "space step: invalid meetingUri"),
    ],
)
def test_create_link_errors_hide_secrets_and_bodies(settings, monkeypatch, step1, step2, expected_step):
    cfg = _meet_cfg(settings)
    responses = [step1] + ([step2] if step2 is not None else [])

    def fake_post(url, **kwargs):
        return responses.pop(0)

    monkeypatch.setattr(meet.requests, "post", fake_post)
    with pytest.raises(meet.MeetError) as exc_info:
        meet.create_link(cfg)
    msg = str(exc_info.value)
    assert msg == expected_step
    for secret in ("super-client-secret-xyz", "super-refresh-token-123", "tok-secret", "secret-body-leak", "forbidden-body"):
        assert secret not in msg


def test_create_link_timeout_hides_secrets(settings, monkeypatch):
    cfg = _meet_cfg(settings)

    def fake_post(url, **kwargs):
        raise requests.Timeout("timed out with super-client-secret-xyz and super-refresh-token-123")

    monkeypatch.setattr(meet.requests, "post", fake_post)
    with pytest.raises(meet.MeetError) as exc_info:
        meet.create_link(cfg)
    msg = str(exc_info.value)
    assert msg == "token step: Timeout"
    assert "super-client-secret-xyz" not in msg
    assert "super-refresh-token-123" not in msg


def test_admin_meet_test(settings, monkeypatch):
    out = io.StringIO()
    assert admin.meet_test(settings, out=out) is False
    assert "not created:" in out.getvalue()

    cfg = _meet_cfg(settings)
    monkeypatch.setattr(meet, "create_link", lambda _cfg: "https://meet.google.com/xyz-abcd-efg")
    out = io.StringIO()
    assert admin.meet_test(cfg, out=out) is True
    assert out.getvalue().strip() == "https://meet.google.com/xyz-abcd-efg"

    def fail_link(_cfg):
        raise meet.MeetError("token step: HTTP 401")

    monkeypatch.setattr(meet, "create_link", fail_link)
    out = io.StringIO()
    assert admin.meet_test(cfg, out=out) is False
    assert out.getvalue().strip() == "not created: token step: HTTP 401"
