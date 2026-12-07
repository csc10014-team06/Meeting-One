"""POST /meetings/{id}/ask. OWNER: the Ask member: replace these contract-stub tests with the real ones.

The real tests must cover: host and participant may ask, a stranger gets 404, 409 before the transcript exists,
citation checking (a segment_id of another meeting and a quote that is not in the segment are both dropped; nothing
valid left -> found false, answer null), 429 over ASK_MAX_PER_MIN, and that asking never changes any task.
"""
import pytest

from backend.tests.conftest import new_client, signup
from backend.tests.test_review import done  # noqa: F401  (fixture: a processed meeting, host + participant Vy)
from backend.services import ask as ask_service

A = "/api/v1"


@pytest.fixture(autouse=True)
def reset_ask_rate_limit():
    ask_service.clear_rate_limits()
    yield
    ask_service.clear_rate_limits()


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


def test_host_and_participant_can_ask(done):  # noqa: F811
    for c in (done["host"], done["vy"]):
        r = c.post(f"{A}/meetings/{done['mid']}/ask", json={"question": "Ai làm báo cáo?"})
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"found", "answer", "citations"}


def test_ask_rejects_blank_question(done):  # noqa: F811
    assert done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "   "}).status_code == 422


def test_ask_not_ready(done, monkeypatch):  # noqa: F811
    monkeypatch.setattr("backend.api.ask.repo.segments", lambda *_: [])
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "question"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_ready"


def test_invalid_and_foreign_citations_are_dropped(done, monkeypatch):  # noqa: F811
    tr = done["host"].get(f"{A}/meetings/{done['mid']}/transcript").json()
    seg = tr["segments"][0]
    import backend.api.ask as ask_api
    original_segments = ask_api.repo.segments
    other = type("ForeignSegment", (), {"meeting_id": "other", "segment_id": "seg_foreign",
                 "speaker_id": seg["speaker_id"], "start_ms": 0, "end_ms": 1, "text": "foreign quote"})()

    def include_foreign(session, meeting_id):
        return [*original_segments(session, meeting_id), other]

    monkeypatch.setattr(ask_api.repo, "segments", include_foreign)
    invalid = [
        {"found": True, "answer": "answer", "citations": [{"segment_id": "missing", "quote": seg["text"]}]},
        {"found": True, "answer": "answer", "citations": [{"segment_id": "seg_foreign", "quote": "foreign quote"}]},
        {"found": True, "answer": "answer", "citations": [{"segment_id": seg["segment_id"], "quote": "invented quote"}]},
    ]
    for result in invalid:
        monkeypatch.setattr(ask_service, "_fake_answer", lambda *_args, value=result: value)
        r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "valid question"})
        assert r.status_code == 200, r.text
        assert r.json() == {"found": False, "answer": None, "citations": []}


def test_citation_metadata_comes_from_the_database(done, monkeypatch):  # noqa: F811
    tr = done["host"].get(f"{A}/meetings/{done['mid']}/transcript").json()
    seg = tr["segments"][0]
    monkeypatch.setattr(ask_service, "_fake_answer", lambda *_: {
        "found": True, "answer": "Grounded answer", "citations": [{
            "segment_id": seg["segment_id"], "quote": seg["text"], "speaker_id": "invented",
            "speaker_name": "invented", "start_ms": 99_999, "end_ms": 100_000,
        }],
    })
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "valid question"})
    assert r.status_code == 200, r.text
    citation = r.json()["citations"][0]
    assert citation["speaker_id"] == seg["speaker_id"]
    assert citation["speaker_name"] == tr["speakers"][0]["display_name"]
    assert citation["start_ms"] == seg["start_ms"] and citation["end_ms"] == seg["end_ms"]


def test_rate_limit_is_per_user_and_asking_does_not_change_tasks(done):  # noqa: F811
    ask_service.clear_rate_limits()
    done["app"].state.settings.ask_max_per_min = 1
    before = done["host"].get(f"{A}/meetings/{done['mid']}/tasks").json()
    body = {"question": "speech-to-text API"}
    assert done["host"].post(f"{A}/meetings/{done['mid']}/ask", json=body).status_code == 200
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json=body)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert done["vy"].post(f"{A}/meetings/{done['mid']}/ask", json=body).status_code == 200
    assert done["host"].get(f"{A}/meetings/{done['mid']}/tasks").json() == before
    ask_service.clear_rate_limits()
