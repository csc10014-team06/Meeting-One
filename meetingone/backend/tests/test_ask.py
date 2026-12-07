"""POST /meetings/{id}/ask. OWNER: the Ask member: replace these contract-stub tests with the real ones.

The real tests must cover: host and participant may ask, a stranger gets 404, 409 before the transcript exists,
citation checking (a segment_id of another meeting and a quote that is not in the segment are both dropped; nothing
valid left -> found false, answer null), 429 over ASK_MAX_PER_MIN, and that asking never changes any task.
"""
from backend.tests.conftest import new_client, signup
from backend.tests.test_review import done  # noqa: F401  (fixture: a processed meeting, host + participant Vy)

A = "/api/v1"


def test_ask_validates_the_question(done):  # noqa: F811
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": ""})
    assert r.status_code == 422
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "x" * 501})
    assert r.status_code == 422


def test_ask_stranger_gets_404(done):  # noqa: F811
    stranger = new_client(done["app"])
    signup(stranger, "x@b.vn", "Hân")
    r = stranger.post(f"{A}/meetings/{done['mid']}/ask", json={"question": "Ai làm báo cáo?"})
    assert r.status_code == 404


def test_ask_is_a_stub_until_the_feature_merges(done):  # noqa: F811
    for c in (done["host"], done["vy"]):
        r = c.post(f"{A}/meetings/{done['mid']}/ask", json={"question": "Ai làm báo cáo?"})
        assert r.status_code == 501
        assert r.json()["error"]["code"] == "not_implemented"
