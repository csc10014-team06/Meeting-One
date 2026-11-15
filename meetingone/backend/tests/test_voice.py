"""Voice samples: consent, minimum length, replace, owner-only, delete removes the file."""
from pathlib import Path

from backend.tests.conftest import new_client, signup, wav_bytes

URL = "/api/v1/me/voice-sample"


def test_upload_needs_consent_and_length(client):
    signup(client, "a@b.vn", "An")
    r = client.post(URL, files={"file": ("v.wav", wav_bytes(25), "audio/wav")})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "consent"
    r = client.post(URL, files={"file": ("v.wav", wav_bytes(5), "audio/wav")}, data={"consent": "true"})
    assert r.status_code == 422 and r.json()["error"]["details"]["duration_ms"] < 20000
    r = client.post(URL, files={"file": ("v.txt", b"hello", "text/plain")}, data={"consent": "true"})
    assert r.status_code == 415


def test_upload_replace_listen_delete(client, settings):
    signup(client, "a@b.vn", "An")
    r = client.post(URL, files={"file": ("blob", wav_bytes(21), "audio/wav")}, data={"consent": "true"})
    assert r.status_code == 201, r.text
    first = r.json()
    assert 20000 <= first["duration_ms"] <= 22000 and first["consent_at"]
    assert client.get("/api/v1/me").json()["has_voice_sample"] is True
    r = client.post(URL, files={"file": ("v.wav", wav_bytes(22, 330), "audio/wav")}, data={"consent": "true"})
    second = r.json()
    files = list((settings.data_dir / "voice").rglob("*.wav"))
    assert len(files) == 1 and files[0].name == f"{second['sample_id']}.wav"  # old sample file is gone
    a = client.get(URL + "/audio")
    assert a.status_code == 200 and a.headers["content-type"] == "audio/wav" and a.content[:4] == b"RIFF"
    other = new_client(client.app)
    signup(other, "b@b.vn", "Bo")
    assert other.get(URL + "/audio").status_code == 404  # only the owner can listen
    assert client.delete(URL).status_code == 204
    assert not list((settings.data_dir / "voice").rglob("*.wav"))
    assert client.get(URL).status_code == 404
    assert client.get("/api/v1/me").json()["has_voice_sample"] is False


def test_webm_from_the_browser_recorder_is_converted(client, tmp_path):
    import subprocess
    from ai.speech.audio import ffmpeg_exe
    src = tmp_path / "s.wav"
    src.write_bytes(wav_bytes(21))
    webm = tmp_path / "s.webm"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src), "-c:a", "libopus", str(webm)], check=True)
    signup(client, "a@b.vn", "An")
    r = client.post(URL, files={"file": ("blob", webm.read_bytes(), "audio/webm;codecs=opus")}, data={"consent": "true"})
    assert r.status_code == 201, r.text
    assert Path(next((client.app.state.settings.data_dir / "voice").rglob("*.wav"))).read_bytes()[:4] == b"RIFF"
