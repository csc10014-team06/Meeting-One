"""Backend test fixtures: a fresh data dir + database per test, the fake pipeline with no delay, TestClient."""
from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.services.pipeline_adapter import FakeAdapter
from backend.settings import Settings

PASSWORD = "matkhau-123"


@pytest.fixture(autouse=True)
def response_contract(monkeypatch):
    """Every response a test receives must follow docs/openapi.yaml (status documented, JSON body valid)."""
    from backend.tests.response_contract import problems

    found: list[str] = []
    original = TestClient.request

    def request(self, method, url, *args, **kwargs):
        r = original(self, method, url, *args, **kwargs)
        found.extend(problems(method.upper(), r.request.url.path, r.status_code,
                              r.headers.get("content-type", ""), r.content))
        return r

    monkeypatch.setattr(TestClient, "request", request)
    yield
    assert not found, "responses differ from docs/openapi.yaml:\n" + "\n".join(dict.fromkeys(found))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "var", env_file=tmp_path / "missing.env", fake_delay=0)


@pytest.fixture
def adapter() -> FakeAdapter:
    return FakeAdapter(delay=0)


@pytest.fixture
def app(settings, adapter):
    return create_app(settings, adapter)


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


def signup(client: TestClient, email: str, display_name: str, nicknames=None) -> dict:
    r = client.post("/api/v1/auth/signup", json={"email": email, "password": PASSWORD, "full_name": display_name + " Full",
                                                 "display_name": display_name, "nicknames": nicknames or []})
    assert r.status_code == 201, r.text
    return r.json()


def new_client(app) -> TestClient:
    """A second browser (its own cookie jar) on the same app."""
    return TestClient(app, base_url="http://127.0.0.1:8000")


def wav_bytes(seconds: float, freq: float = 220.0, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(seconds * rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(n)))
    return buf.getvalue()
