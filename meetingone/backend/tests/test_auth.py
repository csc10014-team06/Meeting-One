"""Sign up, sign in, sign out, /me, /users, rate limit, Origin check."""
from backend.tests.conftest import PASSWORD, new_client, signup


def test_signup_signs_in_and_me(client):
    u = signup(client, "Vy@Example.vn", "Vy", ["Vy Thái", "vy", "Vy Thái"])
    assert u["email"] == "vy@example.vn" and u["nicknames"] == ["Vy Thái"] and u["has_voice_sample"] is False
    cookie = client.cookies.get("mo_session")
    assert cookie and len(cookie) > 30
    me = client.get("/api/v1/me")
    assert me.status_code == 200 and me.json()["display_name"] == "Vy"
    assert "password" not in me.text and "hash" not in me.text


def test_session_cookie_flags(client):
    r = client.post("/api/v1/auth/signup", json={"email": "a@b.vn", "password": PASSWORD, "full_name": "A",
                                                 "display_name": "A"})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "max-age=1209600" in sc


def test_duplicate_email_and_display_name(client):
    signup(client, "a@b.vn", "An")
    r = client.post("/api/v1/auth/signup", json={"email": "A@B.vn", "password": PASSWORD, "full_name": "X",
                                                 "display_name": "Xa"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"
    r = client.post("/api/v1/auth/signup", json={"email": "x@b.vn", "password": PASSWORD, "full_name": "X",
                                                 "display_name": "an"})
    assert r.status_code == 409 and r.json()["error"]["details"]["field"] == "display_name"


def test_signup_validation(client):
    r = client.post("/api/v1/auth/signup", json={"email": "nope", "password": "short", "full_name": "",
                                                 "display_name": "X"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_login_logout_and_same_error(app, client):
    signup(client, "a@b.vn", "An")
    client.post("/api/v1/auth/logout")
    assert client.get("/api/v1/me").status_code == 401
    other = new_client(app)
    bad1 = other.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": "wrong-pass"})
    bad2 = other.post("/api/v1/auth/login", json={"email": "who@b.vn", "password": "wrong-pass"})
    assert bad1.status_code == bad2.status_code == 401 and bad1.json() == bad2.json()
    ok = other.post("/api/v1/auth/login", json={"email": "A@b.vn", "password": PASSWORD})
    assert ok.status_code == 200 and other.get("/api/v1/me").json()["display_name"] == "An"


def test_unauthenticated(client):
    r = client.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"
    client.cookies.set("mo_session", "forged")
    assert client.get("/api/v1/me").status_code == 401


def test_rate_limit_after_5_failures(client):
    signup(client, "a@b.vn", "An")
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": "x" * 8}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"]["details"]["retry_after_s"] > 0


def test_update_me(client):
    signup(client, "a@b.vn", "An")
    signup(new_client(client.app), "b@b.vn", "Bo")
    r = client.patch("/api/v1/me", json={"full_name": "An Trần", "nicknames": ["An T"]})
    assert r.status_code == 200 and r.json()["full_name"] == "An Trần" and r.json()["nicknames"] == ["An T"]
    assert client.patch("/api/v1/me", json={"display_name": "bo"}).status_code == 409
    assert client.patch("/api/v1/me", json={"new_password": "new-pass-99"}).status_code == 422
    other = new_client(client.app)  # the same person signed in on a second browser
    assert other.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": PASSWORD}).status_code == 200
    assert client.patch("/api/v1/me", json={"new_password": "new-pass-99", "current_password": PASSWORD}).status_code == 200
    assert client.get("/api/v1/me").status_code == 200       # this browser stays signed in
    assert other.get("/api/v1/me").status_code == 401        # the other one is signed out
    client.post("/api/v1/auth/logout")
    assert client.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": "new-pass-99"}).status_code == 200


def test_users_search(client):
    signup(client, "a@b.vn", "An")
    signup(new_client(client.app), "vy@b.vn", "Vy")
    items = client.get("/api/v1/users", params={"q": "vy"}).json()["items"]
    assert [u["display_name"] for u in items] == ["Vy"] and items[0]["has_voice_sample"] is False
    assert len(client.get("/api/v1/users").json()["items"]) == 2


def test_cross_site_post_refused(client):
    r = client.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": "x"},
                    headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    r = client.post("/api/v1/auth/login", json={"email": "a@b.vn", "password": "x"},
                    headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 401


def test_health(client):
    h = client.get("/api/v1/health").json()
    assert h["ok"] is True and h["pipeline"] == "fake" and "pipeline_reason" in h


def test_pipeline_mode_follows_the_keys():
    """PIPELINE=auto (default) uses the real AI once both keys are set; the old .env said fake forever."""
    from backend.settings import resolve_pipeline
    keys = {"DEEPINFRA_API_KEY": "x", "LLM_API_KEY": "y"}
    assert resolve_pipeline({})[0] == "fake"
    assert resolve_pipeline({"DEEPINFRA_API_KEY": "x"})[0] == "fake" and "LLM_API_KEY" in resolve_pipeline({"DEEPINFRA_API_KEY": "x"})[1]
    assert resolve_pipeline(keys)[0] == "real"
    assert resolve_pipeline({**keys, "PIPELINE": "auto"})[0] == "real"
    assert resolve_pipeline({"DEEPINFRA_API_KEY": "x", "GEMINI_API_KEY": "y"})[0] == "real"
    assert resolve_pipeline({**keys, "PIPELINE": "fake"})[0] == "fake"
    mode, why = resolve_pipeline({"PIPELINE": "real"})
    assert mode == "real" and "missing" in why
