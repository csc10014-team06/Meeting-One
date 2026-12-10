"""Shared server settings (D18): Secure cookie, sign-up switch, per-IP limits, private directory, upload quotas,
the admin CLI. Every limit is off by default, so the other test files cover the localhost behaviour."""
from __future__ import annotations

import io
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend import admin
from backend.app import create_app
from backend.services.pipeline_adapter import FakeAdapter
from backend.settings import Settings
from backend.tests.conftest import PASSWORD, signup
from backend.tests.test_meetings_flow import upload

A = "/api/v1"


@pytest.fixture
def make(settings):
    """make(**overrides) -> (app, client_factory); client_factory(ip) is a browser at that IP.
    The first client is entered as a context manager so the app's lifespan (migrations, job runner) runs."""
    running = []

    def _make(**kw):
        app = create_app(replace(settings, **kw), FakeAdapter(delay=0))

        def client(ip: str = "10.0.0.1") -> TestClient:
            return TestClient(app, base_url="http://127.0.0.1:8000", client=(ip, 50000))
        running.append(client("127.0.0.1").__enter__())
        return app, client
    yield _make
    for c in reversed(running):
        c.__exit__(None, None, None)


def err(r):
    return r.json()["error"]


# --- cookies, sign-up switch, origin ---------------------------------------------------------------------------

def test_cookie_secure_only_when_asked(make):
    _, c = make()
    r = c().post(f"{A}/auth/signup", json={"email": "a@b.vn", "password": PASSWORD, "full_name": "A",
                                           "display_name": "A", "nicknames": []})
    assert r.status_code == 201 and "secure" not in r.headers["set-cookie"].lower()
    _, c = make(cookie_secure=True)
    r = c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": PASSWORD})
    assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()
    assert "secure" in c().post(f"{A}/auth/logout").headers["set-cookie"].lower()


def test_signup_closed_but_existing_accounts_sign_in(make):
    _, c = make()
    signup(c(), "a@b.vn", "An")
    _, c = make(signup_open=False)
    r = c().post(f"{A}/auth/signup", json={"email": "b@b.vn", "password": PASSWORD, "full_name": "B",
                                           "display_name": "B", "nicknames": []})
    assert r.status_code == 403 and err(r)["code"] == "signup_closed"
    assert c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": PASSWORD}).status_code == 200
    h = c().get(f"{A}/health").json()
    assert h["signup_open"] is False and h["private_directory"] is False


def test_tunnel_origin_is_accepted(make):
    _, c = make(allowed_origins=["https://host.tail1234.ts.net", "http://127.0.0.1:8000"])
    ok = c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": "x" * 8},
                  headers={"Origin": "https://host.tail1234.ts.net"})
    assert ok.status_code == 401  # reached the handler (wrong password), not refused as cross-site
    bad = c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": "x" * 8},
                   headers={"Origin": "http://localhost:3000"})
    assert bad.status_code == 403


# --- per-IP limits -----------------------------------------------------------------------------------------------

def test_signup_limit_per_ip(make):
    _, c = make(signup_per_ip_per_hour=2)
    signup(c("1.1.1.1"), "a@b.vn", "An")
    signup(c("1.1.1.1"), "b@b.vn", "Bo")
    r = c("1.1.1.1").post(f"{A}/auth/signup", json={"email": "c@b.vn", "password": PASSWORD, "full_name": "C",
                                                    "display_name": "Ca", "nicknames": []})
    assert r.status_code == 429 and err(r)["details"]["retry_after_s"] > 0
    signup(c("2.2.2.2"), "c@b.vn", "Ca")  # another network is not affected


def test_failed_logins_from_one_ip_do_not_lock_the_owner_elsewhere(make):
    _, c = make()
    signup(c("9.9.9.9"), "vy@b.vn", "Vy")
    attacker = c("6.6.6.6")
    for _ in range(5):
        assert attacker.post(f"{A}/auth/login", json={"email": "vy@b.vn", "password": "x" * 8}).status_code == 401
    assert attacker.post(f"{A}/auth/login", json={"email": "vy@b.vn", "password": PASSWORD}).status_code == 429
    assert c("9.9.9.9").post(f"{A}/auth/login", json={"email": "vy@b.vn", "password": PASSWORD}).status_code == 200


def test_failed_logins_per_ip_across_emails(make):
    _, c = make(login_ip_max_failures=3)
    signup(c("9.9.9.9"), "vy@b.vn", "Vy")
    spray = c("6.6.6.6")
    for e in ("a@b.vn", "b@b.vn", "c@b.vn"):
        assert spray.post(f"{A}/auth/login", json={"email": e, "password": "x" * 8}).status_code == 401
    assert spray.post(f"{A}/auth/login", json={"email": "vy@b.vn", "password": PASSWORD}).status_code == 429
    assert c("9.9.9.9").post(f"{A}/auth/login", json={"email": "vy@b.vn", "password": PASSWORD}).status_code == 200


# --- private directory ---------------------------------------------------------------------------------------------

def test_private_directory(make):
    _, c = make(private_directory=True)
    a, b, x = c(), c(), c()
    signup(a, "long@b.vn", "Long")
    b_id = signup(b, "vy@b.vn", "Vy")["user_id"]
    x_id = signup(x, "x@b.vn", "Xa")["user_id"]
    names = lambda cl, q="": [u["display_name"] for u in cl.get(f"{A}/users", params={"q": q}).json()["items"]]  # noqa: E731
    assert names(a) == ["Long"]                       # a new account sees only itself
    assert names(a, "vy") == [] and names(a, "b.vn") == ["Long"]
    assert names(a, "VY@b.vn") == ["Vy"]              # exact e-mail finds a new person...
    r = a.post(f"{A}/projects", json={"name": "P", "member_ids": [b_id, x_id]})
    assert r.status_code == 422                       # ...but a guessed id answers like an unknown user
    r = a.post(f"{A}/projects", json={"name": "P", "member_ids": [b_id]})
    assert r.status_code == 201, r.text
    pid = r.json()["project_id"]
    assert err(a.post(f"{A}/projects/{pid}/members", json={"user_id": x_id}))["message"] == "unknown user"
    assert err(upload(a, [x_id]))["details"]["unknown"] == [x_id]
    assert names(b) == ["Long", "Vy"] and names(a) == ["Long", "Vy"]  # project members see each other
    assert upload(a, [b_id]).status_code == 202
    assert c().get(f"{A}/health").json()["private_directory"] is True


# --- upload quotas ---------------------------------------------------------------------------------------------------

def _folders(app):
    d = app.state.settings.data_dir / "meetings"
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def test_meetings_per_day_survives_delete(make):
    app, c = make(quota_meetings_per_day=1)
    host = c()
    signup(host, "a@b.vn", "An")
    r = upload(host)
    assert r.status_code == 202
    mid = r.json()["meeting_id"]
    r = upload(host)
    assert r.status_code == 429 and err(r)["details"]["quota"] == "meetings_per_day"
    assert err(r)["details"]["retry_after_s"] > 0 and _folders(app) == [mid]
    app.state.jobs.wait_idle()
    assert host.delete(f"{A}/meetings/{mid}").status_code == 204
    assert upload(host).status_code == 429             # deleting does not give the quota back
    other = c()
    signup(other, "b@b.vn", "Bo")
    assert upload(other).status_code == 202            # the quota is per person


def test_meetings_per_day_exempt_email(make):
    _, c = make(quota_meetings_per_day=1, quota_exempt_emails=frozenset({"a@b.vn"}))
    exempt, other = c(), c()
    signup(exempt, "A@B.VN", "An")   # exemption matches case-insensitively
    signup(other, "b@b.vn", "Bo")
    assert upload(exempt).status_code == 202
    assert upload(exempt).status_code == 202     # the exempt account is not limited
    assert upload(other).status_code == 202
    assert upload(other).status_code == 429 and err(upload(other))["details"]["quota"] == "meetings_per_day"


def test_audio_minutes_per_person_and_server(make):
    app, c = make(quota_audio_min_per_day=1, daily_audio_min_limit=2)
    a, b = c(), c()
    signup(a, "a@b.vn", "An")
    signup(b, "b@b.vn", "Bo")
    r = upload(a, seconds=40)
    assert r.status_code == 202
    app.state.jobs.wait_idle()
    assert a.get(f"{A}/meetings/{r.json()['meeting_id']}").json()["audio"]["duration_ms"] >= 39_000
    r = upload(a, seconds=30)
    assert r.status_code == 429 and err(r)["details"]["quota"] == "audio_min_per_day"
    assert upload(b, seconds=50).status_code == 202
    r = upload(b, seconds=40)                           # 50 s + 40 s is over b's 1 minute
    assert r.status_code == 429
    app2, c2 = make(daily_audio_min_limit=1)            # server cap alone, same data dir: 90 s already used
    d = c2()
    signup(d, "d@b.vn", "Do")
    r = upload(d, seconds=5)
    assert r.status_code == 429 and err(r)["details"]["quota"] == "server_audio_min_per_day"
    assert len(_folders(app2)) == 2                     # only the two accepted uploads stay on disk


def test_max_audio_length(make):
    app, c = make(max_audio_min=1)
    a = c()
    signup(a, "a@b.vn", "An")
    r = upload(a, seconds=70)
    assert r.status_code == 413 and err(r)["code"] == "audio_too_long" and _folders(app) == []
    assert upload(a, seconds=50).status_code == 202


def test_storage_and_disk(make):
    app, c = make(user_storage_mb=1)
    a = c()
    signup(a, "a@b.vn", "An")
    r = upload(a, seconds=40)                           # 1.28 MB of wav
    assert r.status_code == 429 and err(r)["details"]["quota"] == "storage_mb" and _folders(app) == []
    assert upload(a, seconds=10).status_code == 202
    app, c = make(min_free_disk_gb=10 ** 9)
    b = c()
    signup(b, "b@b.vn", "Bo")
    r = upload(b)
    assert r.status_code == 507 and err(r)["code"] == "server_storage_full"


# --- settings and admin CLI -----------------------------------------------------------------------------------------

def test_settings_from_env(tmp_path, monkeypatch):
    for k, v in {"COOKIE_SECURE": "true", "SIGNUP_OPEN": "no", "PRIVATE_DIRECTORY": "1", "QUOTA_MEETINGS_PER_DAY": "3",
                 "QUOTA_EXEMPT_EMAILS": " A@b.vn ,C@d.vn,",
                 "QUOTA_AUDIO_MIN_PER_DAY": "60", "DAILY_AUDIO_MIN_LIMIT": "300", "MAX_AUDIO_MIN": "90",
                 "USER_STORAGE_MB": "1024", "MIN_FREE_DISK_GB": "10", "SIGNUP_PER_IP_PER_HOUR": "5",
                 "LOGIN_IP_MAX_FAILURES": "30",
                 "ALLOWED_ORIGINS": "https://h.t.ts.net, http://127.0.0.1:8000"}.items():
        monkeypatch.setenv(k, v)
    s = Settings.from_env(tmp_path / "missing.env")
    assert (s.cookie_secure, s.signup_open, s.private_directory) == (True, False, True)
    assert (s.quota_meetings_per_day, s.quota_audio_min_per_day, s.daily_audio_min_limit, s.max_audio_min) == (3, 60, 300, 90)
    assert s.quota_exempt_emails == {"a@b.vn", "c@d.vn"}
    assert (s.user_storage_mb, s.min_free_disk_gb, s.signup_per_ip_per_hour, s.login_ip_max_failures) == (1024, 10, 5, 30)
    assert s.allowed_origins == ["https://h.t.ts.net", "http://127.0.0.1:8000"] and s.quotas_on
    monkeypatch.setenv("COOKIE_SECURE", "maybe")
    with pytest.raises(ValueError):
        Settings.from_env(tmp_path / "missing.env")


def test_admin_users_usage_lock(make, settings):
    app, c = make()
    a = c()
    signup(a, "a@b.vn", "An")
    assert upload(a, seconds=6).status_code == 202
    app.state.jobs.wait_idle()
    out = io.StringIO()
    rows = admin.users(settings, out)
    assert rows[0]["email"] == "a@b.vn" and rows[0]["meetings_24h"] == 1 and "a@b.vn" in out.getvalue()
    assert admin.usage(settings, out)["meetings_24h"] == 1
    assert admin.lock(settings, "A@b.vn", out=out) is True
    assert a.get(f"{A}/me").status_code == 401                      # signed out everywhere
    assert c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": PASSWORD}).status_code == 401
    assert admin.lock(settings, "nobody@b.vn", out=out) is False


# --- review fixes: races, oracles, voice samples -------------------------------------------------------------------

def test_parallel_uploads_cannot_pass_the_quota_together(make):
    import threading
    app, c = make(quota_meetings_per_day=2)
    signup(c(), "a@b.vn", "An")
    cookie = c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": PASSWORD}).cookies
    codes = []

    def one():
        cl = c()
        cl.cookies.update(cookie)
        codes.append(upload(cl, seconds=3).status_code)
    threads = [threading.Thread(target=one) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [202, 202] + [429] * 6
    assert len(_folders(app)) == 2


def test_upload_finishing_does_not_count_twice(make, monkeypatch):
    """Regression: between committing the meeting row and releasing its reservation, a second upload saw the same
    meeting twice (database + reservation) and got a false 429 (flaky CI on the parallel test above)."""
    import threading
    import time

    from backend.api import meetings as meetings_api
    _, c = make(quota_meetings_per_day=2)
    signup(c(), "a@b.vn", "An")
    cookie = c().post(f"{A}/auth/login", json={"email": "a@b.vn", "password": PASSWORD}).cookies
    real, first = meetings_api.serialize.meeting, threading.Event()

    def slow(*a, **k):  # the first upload's row is committed, its response is still being built
        if not first.is_set():
            first.set()
            time.sleep(0.5)
        return real(*a, **k)
    monkeypatch.setattr(meetings_api.serialize, "meeting", slow)
    codes = []

    def one():
        cl = c()
        cl.cookies.update(cookie)
        codes.append(upload(cl, seconds=3).status_code)
    t = threading.Thread(target=one)
    t.start()
    assert first.wait(10)
    one()
    t.join()
    assert sorted(codes) == [202, 202]


def test_signup_attempts_on_taken_emails_count(make):
    _, c = make(signup_per_ip_per_hour=3)
    signup(c("1.1.1.1"), "a@b.vn", "An")
    probe = c("1.1.1.1")
    body = {"password": PASSWORD, "full_name": "P", "nicknames": []}
    assert probe.post(f"{A}/auth/signup", json={**body, "email": "a@b.vn", "display_name": "P1"}).status_code == 409
    assert probe.post(f"{A}/auth/signup", json={**body, "email": "b@b.vn", "display_name": "P2"}).status_code == 201
    r = probe.post(f"{A}/auth/signup", json={**body, "email": "c@b.vn", "display_name": "P3"})
    assert r.status_code == 429                         # the 409 probe used one of the 3 attempts


def test_voice_sample_length_cap(make):
    from backend.tests.conftest import wav_bytes
    _, c = make(max_voice_sec=25)
    a = c()
    signup(a, "a@b.vn", "An")
    r = a.post(f"{A}/me/voice-sample", files={"file": ("v.wav", wav_bytes(40), "audio/wav")}, data={"consent": "true"})
    assert r.status_code == 422 and r.json()["error"]["details"]["max_ms"] == 25_000
    r = a.post(f"{A}/me/voice-sample", files={"file": ("v.wav", wav_bytes(21), "audio/wav")}, data={"consent": "true"})
    assert r.status_code == 201


def test_audio_length_is_decoded_not_read_from_the_header(make, monkeypatch):
    from backend.services import storage
    app, c = make(max_audio_min=1)
    a = c()
    signup(a, "a@b.vn", "An")
    monkeypatch.setattr(storage, "duration_ms", lambda path: 1_000)  # a header claiming one second
    r = upload(a, seconds=70)
    assert r.status_code == 413 and err(r)["code"] == "audio_too_long"


def test_admin_add_creates_team_accounts_while_signup_is_closed(make, settings):
    _, c = make(signup_open=False)
    assert c().post(f"{A}/auth/signup", json={"email": "x@b.vn", "password": PASSWORD, "full_name": "X",
                                              "display_name": "X"}).status_code == 403
    out = io.StringIO()
    pw = admin.add(settings, "MNhat@B.vn", "M.Nhật", out=out)
    assert pw and pw in out.getvalue()
    me = c().post(f"{A}/auth/login", json={"email": "mnhat@b.vn", "password": pw})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Đặng Minh Nhật"          # team defaults from backend/seed.py
    assert admin.add(settings, "mnhat@b.vn", "Someone", out=out) is None   # e-mail taken
    assert admin.add(settings, "other@b.vn", "m.nhật", out=out) is None    # display name taken
    assert admin.add(settings, "not-an-email", "Z", out=out) is None
    assert admin.add(settings, "guest@b.vn", "Guest", full_name="Khách", nicknames=[], out=out)
