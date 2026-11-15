"""backend.runs: timing and cost per AI step, from pipeline_runs (including failed runs)."""
from backend.runs import _table, summarize
from backend.tests.conftest import signup
from backend.tests.test_meetings_flow import upload

A = "/api/v1"


def test_runs_report_lists_each_step(app, client):
    signup(client, "a@b.vn", "An")
    app.state.adapter.fail = "llm"
    mid = upload(client).json()["meeting_id"]
    app.state.jobs.wait_idle()
    client.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    client.post(f"{A}/meetings/{mid}/retry")
    app.state.jobs.wait_idle()
    rows = summarize(app.state.db, mid)
    assert [(r["step"], r["ok"]) for r in rows] == [("speech", True), ("llm", False), ("llm", True)]
    assert rows[1]["error"] == "llm_failed" and all(r["seconds"] is not None for r in rows)
    text = _table(rows)
    assert mid in text and "NO" in text and "llm_failed" in text
    assert _table([]) == "no pipeline runs yet"
