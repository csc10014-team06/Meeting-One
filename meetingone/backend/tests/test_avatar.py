"""Profile pictures: only real PNG/JPEG/WebP up to 2 MB, a new URL per picture, old file removed, signed-in only."""
from backend.tests.conftest import new_client, signup

URL = "/api/v1/me/avatar"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 64


def test_set_replace_delete(client, settings):
    me = signup(client, "a@b.vn", "An")
    assert client.get("/api/v1/me").json()["avatar_url"] is None
    r = client.put(URL, files={"file": ("me.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    first = r.json()["avatar_url"]
    assert first.startswith(f"/api/v1/avatars/u{me['user_id']}-") and first.endswith(".png")
    pic = client.get(first)
    assert pic.status_code == 200 and pic.content == PNG
    assert pic.headers["content-type"] == "image/png" and pic.headers["x-content-type-options"] == "nosniff"

    second = client.put(URL, files={"file": ("x.bin", WEBP, "application/octet-stream")}).json()["avatar_url"]
    assert second != first and second.endswith(".webp")  # type from the bytes, not the name
    assert [p.name for p in (settings.data_dir / "avatars").iterdir()] == [second.rsplit("/", 1)[1]]
    assert client.get(first).status_code == 404

    assert client.delete(URL).json()["avatar_url"] is None
    assert list((settings.data_dir / "avatars").iterdir()) == []


def test_refuses_other_files(client):
    signup(client, "a@b.vn", "An")
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert client.put(URL, files={"file": ("a.png", svg, "image/png")}).status_code == 415
    assert client.put(URL, files={"file": ("a.png", b"", "image/png")}).status_code == 422
    big = b"\xff\xd8\xff" + b"\x00" * (2 * 1024 * 1024)
    assert client.put(URL, files={"file": ("a.jpg", big, "image/jpeg")}).status_code == 413
    assert client.get("/api/v1/me").json()["avatar_url"] is None


def test_others_see_it_but_not_signed_out(app, client):
    signup(client, "a@b.vn", "An")
    url = client.put(URL, files={"file": ("me.png", PNG, "image/png")}).json()["avatar_url"]
    other = new_client(app)
    assert other.get(url).status_code == 401
    signup(other, "c@d.vn", "Chi")
    assert other.get(url).status_code == 200
    assert other.get("/api/v1/avatars/..%2F..%2Fmeetingone.db").status_code == 404
    users = other.get("/api/v1/users", params={"q": "a@b.vn"}).json()["items"]
    assert [u["avatar_url"] for u in users if u["email"] == "a@b.vn"] == [url]
