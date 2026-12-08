"""Demo mode: the built frontend is served by FastAPI (deep links work, /api is not shadowed); the seed is idempotent."""
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.seed import DEMO_ID, DEMO_PASSWORD, TEST_ID, TEST_PROJECT, seed, seed_test_meeting
from backend.services.pipeline_adapter import FakeAdapter


def test_serves_the_spa(settings, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    settings.frontend_dist = dist
    with TestClient(create_app(settings, FakeAdapter(delay=0))) as c:
        assert "id=root" in c.get("/").text
        assert "id=root" in c.get("/meetings/mtg_x/review").text  # deep link
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/favicon.svg").text == "<svg/>"
        assert c.get("/api/v1/health").json()["ok"] is True
        r = c.get("/api/v1/nope")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        assert "id=root" in c.get("/../../etc/passwd").text  # no path traversal: falls back to index.html


def test_seed_creates_a_labelled_demo_meeting(settings):
    first = seed(settings)
    assert len(first["users"]) == 7 and first["meeting"] == DEMO_ID and first["project"]
    assert seed(settings) == {"users": [], "meeting": None, "project": None}  # idempotent
    with TestClient(create_app(settings, FakeAdapter(delay=0)), base_url="http://127.0.0.1:8000") as c:
        assert c.post("/api/v1/auth/login", json={"email": "long@meetingone.test", "password": DEMO_PASSWORD}).status_code == 200
        mt = c.get(f"/api/v1/meetings/{DEMO_ID}").json()
        assert mt["is_demo"] and mt["simulated"] and mt["review_state"] == "in_review" and mt["my_role"] == "host" and len(mt["participants"]) == 7
        tasks = c.get(f"/api/v1/meetings/{DEMO_ID}/tasks").json()["tasks"]
        assert tasks and all(t["assignee"]["user_id"] for t in tasks if t["assignee"]["display_name"])
        assert c.get(f"/api/v1/meetings/{DEMO_ID}/audio", headers={"Range": "bytes=0-99"}).status_code == 206
        assert mt["project"]["name"] == first["project"]
        p = c.get("/api/v1/projects").json()["items"][0]
        assert p["my_role"] == "owner" and len(p["members"]) == 7


def test_seed_test_meeting_hosted_by_truyen(settings):
    seed(settings)
    first = seed_test_meeting(settings)
    assert first == {"project": TEST_PROJECT, "meeting": TEST_ID}
    assert seed_test_meeting(settings) == {"project": None, "meeting": None}  # idempotent
    with TestClient(create_app(settings, FakeAdapter(delay=0)), base_url="http://127.0.0.1:8000") as c:
        assert c.post("/api/v1/auth/login", json={"email": "truyen@meetingone.test", "password": DEMO_PASSWORD}).status_code == 200
        mt = c.get(f"/api/v1/meetings/{TEST_ID}").json()
        assert mt["my_role"] == "host" and mt["review_state"] == "in_review" and len(mt["participants"]) == 7
        assert 14 * 60_000 < mt["audio"]["duration_ms"] < 16 * 60_000 and mt["project"]["name"] == TEST_PROJECT
        tasks = c.get(f"/api/v1/meetings/{TEST_ID}/tasks").json()["tasks"]
        named = [t for t in tasks if t["assignee"]["display_name"]]
        assert len(tasks) == 15 and named and all(t["assignee"]["user_id"] for t in named)

