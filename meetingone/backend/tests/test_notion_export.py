"""Export of a confirmed meeting to Notion (D20 plan 2): trigger, states, no duplicates, retry, restart, e-mail gate.
No network: the app's client is the fake one or the scripted one below."""
import sqlite3
import threading

import pytest

from backend.app import create_app
from backend.db import models as m
from backend.db.models import NotionExport, NotionTaskPage
from backend.db.session import MIGRATIONS, upgrade
from backend.services import export_notion
from backend.services.notion import NotionError, Page
from backend.services.pipeline_adapter import FakeAdapter
from backend.settings import Settings
from backend.tests.conftest import new_client, signup
from backend.tests.test_meetings_flow import upload, voice

A = "/api/v1"


class Notion:
    """Keeps the created pages like Notion would. `fail`: {task_id: error} raised when that task is created."""
    fake = False

    def __init__(self, fail=None):
        self.pages, self.created, self.lookups, self.fail = {}, [], 0, dict(fail or {})
        self.lookup_error = None

    def existing_pages(self, meeting_id):
        self.lookups += 1
        if self.lookup_error:
            raise self.lookup_error
        return {k: p for k, p in self.pages.items() if k.startswith(f"{meeting_id}/")}

    def create_page(self, properties, children):
        key = properties["MeetingOne ID"]["rich_text"][0]["text"]["content"]
        error = self.fail.get(key.split("/")[1])
        if error:
            raise error
        self.created.append(key)
        self.pages[key] = Page(f"page-{len(self.pages) + 1}", f"https://notion.so/{key}")
        return self.pages[key]


class Review:
    """A meeting in review: host Long, participant Vy; the first task is rejected, the others belong to Vy."""

    def __init__(self, app, host):
        self.app, self.host = app, host
        signup(host, "host@b.vn", "Long")
        self.vy = vy = new_client(app)
        self.vy_id = vy_id = signup(vy, "vy@b.vn", "Vy")["user_id"]
        voice(host)
        voice(vy)
        self.mid = upload(host, [vy_id]).json()["meeting_id"]
        app.state.jobs.wait_idle()
        host.post(f"{A}/meetings/{self.mid}/speakers/confirm")
        app.state.jobs.wait_idle()
        ids = [t["task_id"] for t in host.get(f"{A}/meetings/{self.mid}/tasks").json()["tasks"]]
        assert len(ids) >= 3
        self.rejected, self.kept = ids[0], ids[1:]
        host.patch(f"{A}/meetings/{self.mid}/tasks/{self.rejected}", json={"status": "rejected"})
        for tid in self.kept:
            host.patch(f"{A}/meetings/{self.mid}/tasks/{tid}", json={"assignees": [{"user_id": vy_id}]})

    def confirm(self, wait=True):
        r = self.host.post(f"{A}/meetings/{self.mid}/confirm", json={"approve_drafts": True})
        assert r.status_code == 200, r.text
        if wait:
            self.app.state.jobs.wait_idle()
        return r.json()

    def export_again(self):
        self.app.state.jobs.submit_export(self.mid).result(timeout=10)

    @property
    def export(self):
        with self.app.state.db.session() as s:
            return s.get(NotionExport, self.mid)

    @property
    def pages(self):
        with self.app.state.db.session() as s:
            return {p.task_id: p for p in s.query(NotionTaskPage).filter_by(meeting_id=self.mid)}

    def key(self, task_id):
        return f"{self.mid}/{task_id}"


@pytest.fixture
def review(app, client):
    return Review(app, client)


@pytest.fixture
def notion(app):
    app.state.jobs.notion = Notion()
    return app.state.jobs.notion


def test_confirm_exports_the_approved_tasks_with_the_fake_client(review):
    assert review.export is None
    assert review.confirm()["review_state"] == "confirmed"
    assert (review.export.state, review.export.error) == ("fake", None)
    assert set(review.pages) == set(review.kept)  # the rejected task stays out
    assert all(p.page_id.startswith("fake-") and p.exported_at and "notion.example" in p.url
               for p in review.pages.values())
    sent = {p["MeetingOne ID"]["rich_text"][0]["text"]["content"]: p for p, _ in review.app.state.jobs.notion.created}
    task = next(t for t in review.host.get(f"{A}/meetings/{review.mid}/tasks").json()["tasks"]
                if t["task_id"] == review.kept[0])
    page = sent[review.key(task["task_id"])]
    assert page["Name"]["title"][0]["text"]["content"] == task["title"]
    assert page["Assignees"] == {"multi_select": [{"name": "Vy"}]}
    assert task["evidence"][0]["quote"] in page["Evidence"]["rich_text"][0]["text"]["content"]
    assert page["MeetingOne link"]["url"].startswith(f"http://127.0.0.1:8000/meetings/{review.mid}?")


def test_a_refused_confirm_exports_nothing(review, notion):
    r = review.host.patch(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}", json={"assignees": []})
    assert r.status_code == 200
    r = review.host.post(f"{A}/meetings/{review.mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 409
    review.app.state.jobs.wait_idle()
    assert review.export is None and notion.lookups == 0


def test_a_meeting_that_is_not_confirmed_is_never_sent(review, notion):
    """Rule 1: one approved task is not enough, the host has to confirm the meeting."""
    review.host.patch(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}", json={"status": "approved"})
    review.export_again()
    assert review.export is None and notion.lookups == 0 and notion.created == []


def test_a_rolled_back_confirm_exports_nothing(review, notion):
    s = review.app.state.db.Session()
    mt = s.get(m.Meeting, review.mid)
    mt.review_state, mt.confirmed_at = "confirmed", m.now_iso()
    export_notion.request_export(s, mt, review.app.state.settings)
    s.flush()
    s.rollback()
    s.commit()
    s.close()
    review.app.state.jobs.wait_idle()
    assert review.export is None and notion.lookups == 0


def test_only_confirm_starts_an_export(review, notion):
    """A repair script that sets review_state itself sends nothing to Notion: only confirm() checked the tasks."""
    with review.app.state.db.session() as s:
        mt = s.get(m.Meeting, review.mid)
        mt.review_state, mt.confirmed_at = "confirmed", m.now_iso()
    review.app.state.jobs.wait_idle()
    assert review.export is None and notion.lookups == 0 and notion.created == []


def test_second_run_creates_nothing(review, notion):
    review.confirm()
    assert review.export.state == "done"
    assert notion.created == [review.key(t) for t in review.kept]
    review.export_again()
    assert len(notion.created) == len(review.kept) and notion.lookups == 1
    assert review.export.state == "done"


def test_a_page_already_in_notion_is_reused(review, notion):
    """The server stopped after Notion created the page and before its id was saved."""
    notion.pages[review.key(review.kept[0])] = Page("lost-page", "https://notion.so/lost")
    review.confirm()
    assert review.key(review.kept[0]) not in notion.created
    assert review.pages[review.kept[0]].page_id == "lost-page" and review.export.state == "done"


def test_one_task_fails_and_only_that_one_is_retried(review, notion):
    bad = review.kept[0]
    notion.fail[bad] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    assert review.export.state == "partial"
    assert review.pages[bad].error == "Notion HTTP 400 validation_error" and review.pages[bad].page_id is None
    assert len(notion.created) == len(review.kept) - 1  # the tasks after it were still sent
    notion.fail.clear()
    notion.created.clear()
    review.export_again()
    assert notion.created == [review.key(bad)]
    assert review.export.state == "done" and review.pages[bad].error is None


def test_an_error_that_hits_every_task_stops_the_export(review, notion):
    notion.fail[review.kept[1]] = NotionError("Notion HTTP 401 unauthorized", stop=True)
    review.confirm()
    assert review.export.state == "partial"
    assert notion.created == [review.key(review.kept[0])]
    assert {t for t, p in review.pages.items() if p.error} == set(review.kept[1:])


def test_notion_not_reachable(review, notion):
    notion.lookup_error = NotionError("cannot reach Notion (ConnectionError)", stop=True)
    review.confirm()
    assert (review.export.state, review.export.error) == ("failed", "cannot reach Notion (ConnectionError)")
    assert notion.created == []  # without the lookup a page could be created twice
    notion.lookup_error = None
    review.export_again()
    assert (review.export.state, review.export.error) == ("done", None)


def test_a_bug_marks_the_export_failed(review, notion):
    notion.lookup_error = KeyError("secret detail")
    review.confirm()
    assert (review.export.state, review.export.error) == ("failed", "internal error (KeyError)")


def test_a_fake_export_can_be_done_for_real_later(review):
    review.confirm()
    assert review.export.state == "fake"
    real = review.app.state.jobs.notion = Notion()
    review.export_again()
    assert len(real.created) == len(review.kept) and review.export.state == "done"
    assert not any(p.page_id.startswith("fake-") for p in review.pages.values())


def test_restart_continues_a_pending_export(review, notion, settings):
    review.confirm()
    first = review.kept[0]
    with review.app.state.db.session() as s:  # as if the server stopped after the first task
        s.get(NotionExport, review.mid).state = "pending"
        for tid in review.kept[1:]:
            s.delete(s.get(NotionTaskPage, (review.mid, tid)))
    for tid in review.kept[2:]:
        del notion.pages[review.key(tid)]
    notion.created.clear()
    again = create_app(settings, FakeAdapter(delay=0))
    again.state.jobs.notion = notion
    again.state.jobs.recover()
    again.state.jobs.wait_idle()
    assert notion.created == [review.key(t) for t in review.kept[2:]]
    assert review.export.state == "done" and set(review.pages) == {first, *review.kept[1:]}


def test_a_task_deleted_during_the_export_does_not_leave_it_pending(review, notion):
    create = notion.create_page

    def create_and_delete(properties, children):
        page = create(properties, children)
        with review.app.state.db.session() as s:
            s.delete(s.get(m.Task, (review.mid, review.kept[0])))
        return page

    notion.create_page = create_and_delete
    review.confirm()
    assert notion.created == [review.key(review.kept[0])] and review.export.state == "failed"
    notion.create_page = create
    review.export_again()
    assert review.export.state == "done" and set(review.pages) == set(review.kept[1:])


@pytest.mark.parametrize("change, warned", [({}, True), ({"signup_open": False}, False),
                                            ({"notion_export_emails": frozenset({"host@b.vn"})}, False)])
def test_start_up_warns_when_anyone_could_write_to_notion(app, notion, caplog, change, warned):
    for k, v in change.items():
        setattr(app.state.settings, k, v)
    upgrade(app.state.settings.db_url)
    app.state.jobs.recover()
    assert ("NOTION_EXPORT_EMAILS is empty" in caplog.text) is warned


def test_export_does_not_wait_for_a_long_recording(review, notion):
    release = threading.Event()
    blocked = review.app.state.jobs.pool.submit(release.wait, 20)
    try:
        review.confirm(wait=False)
        review.app.state.jobs.submit_export(review.mid).result(timeout=10)
        assert review.export.state == "done" and not blocked.done()
    finally:
        release.set()


def test_deleting_the_meeting_removes_its_rows(review, notion):
    review.confirm()
    assert review.host.delete(f"{A}/meetings/{review.mid}").status_code == 204
    assert review.export is None and review.pages == {}
    review.export_again()  # a late job for a deleted meeting ends quietly
    assert review.export is None


@pytest.mark.parametrize("change, state", [
    ({"notion_mode": "off"}, None),
    ({"notion_export_emails": frozenset({"someone@else.vn"})}, "skipped"),
    ({"notion_export_emails": frozenset({"host@b.vn"})}, "fake")])
def test_who_may_export(tmp_path, change, state):
    from fastapi.testclient import TestClient
    app = create_app(Settings(data_dir=tmp_path / "var", env_file=tmp_path / "missing.env", fake_delay=0, **change),
                     FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        r = Review(app, c)
        assert r.confirm()["review_state"] == "confirmed"  # the confirm itself never depends on Notion
        assert (r.export.state if r.export else None) == state
        assert bool(r.pages) is (state == "fake")


# ---- API (contract 0.4.0) ----
def test_the_api_shows_the_export(review, notion):
    m0 = review.confirm(wait=False)
    assert m0["export_state"] == "pending" and m0["export_error"] is None
    review.app.state.jobs.wait_idle()
    mt = review.host.get(f"{A}/meetings/{review.mid}").json()
    assert (mt["export_state"], mt["export_error"]) == ("done", None)
    tasks = {t["task_id"]: t for t in review.host.get(f"{A}/meetings/{review.mid}/tasks").json()["tasks"]}
    kept = tasks[review.kept[0]]
    assert kept["notion_url"] == f"https://notion.so/{review.key(review.kept[0])}" and kept["exported_at"]
    assert kept["export_error"] is None
    assert (tasks[review.rejected]["notion_url"], tasks[review.rejected]["exported_at"]) == (None, None)
    vy_items = review.vy.get(f"{A}/me/tasks").json()["items"]
    assert {x["task_id"] for x in vy_items if x["notion_url"]} == set(review.kept)


def test_fake_pages_have_no_link(review):
    review.confirm()
    t = review.host.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert t["exported_at"] and t["notion_url"] is None  # the UI says "Xuất thử" (D07)
    assert review.host.get(f"{A}/meetings/{review.mid}").json()["export_state"] == "fake"


def test_a_failed_task_shows_why(review, notion):
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error: Name is too long")
    review.confirm()
    t = review.host.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert (t["exported_at"], t["notion_url"]) == (None, None)
    assert t["export_error"] == "Notion HTTP 400 validation_error: Name is too long"
    notion.lookup_error = NotionError("cannot reach Notion (ConnectionError)", stop=True)
    assert review.host.post(f"{A}/meetings/{review.mid}/export/notion/retry").status_code == 202
    review.app.state.jobs.wait_idle()
    mt = review.host.get(f"{A}/meetings/{review.mid}").json()
    assert (mt["export_state"], mt["export_error"]) == ("partial", "cannot reach Notion (ConnectionError)")


def test_project_counts_only_tasks_in_notion(review, notion):
    host, vy_id = review.host, review.vy_id
    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [vy_id]}).json()["project_id"]
    assert host.put(f"{A}/meetings/{review.mid}/project", json={"project_id": pid}).status_code == 200
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    ov = review.vy.get(f"{A}/projects/{pid}/overview").json()
    n = len(review.kept)
    assert (ov["project"]["stats"]["tasks"], ov["project"]["stats"]["exported"]) == (n, n - 1)
    vy = next(x for x in ov["by_member"] if x["user_id"] == vy_id)
    assert (vy["total"], vy["exported"]) == (n, n - 1)


def test_only_the_host_sees_why_the_export_failed(review, notion):
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error: property Deadline")
    review.confirm()
    host_task = review.host.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert host_task["export_error"] == "Notion HTTP 400 validation_error: property Deadline"
    vy_task = review.vy.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert vy_task["export_error"] is None and vy_task["exported_at"] is None
    assert all(x["export_error"] is None for x in review.vy.get(f"{A}/meetings/{review.mid}/tasks").json()["tasks"])
    assert all(x["export_error"] is None for x in review.vy.get(f"{A}/me/tasks").json()["items"])
    notion.lookup_error = NotionError("NOTION_TOKEN and NOTION_DATABASE_ID must be set in .env", stop=True)
    review.host.post(f"{A}/meetings/{review.mid}/export/notion/retry")
    review.app.state.jobs.wait_idle()
    assert "NOTION_TOKEN" in review.host.get(f"{A}/meetings/{review.mid}").json()["export_error"]
    assert review.vy.get(f"{A}/meetings/{review.mid}").json()["export_error"] is None


def test_people_outside_the_meeting_get_nothing(review, notion, app):
    review.confirm()
    stranger = new_client(app)
    signup(stranger, "x@b.vn", "Xa")
    seg = review.host.get(f"{A}/meetings/{review.mid}/transcript").json()["segments"][0]["segment_id"]
    for method, url, body in [("post", f"/meetings/{review.mid}/export/notion/retry", None),
                              ("patch", f"/meetings/{review.mid}/segments/{seg}", {"text": "x"}),
                              ("post", f"/me/tasks/{review.mid}/{review.kept[0]}/flag", {"reason": "other"})]:
        assert getattr(stranger, method)(f"{A}{url}", **({"json": body} if body else {})).status_code == 404
    r = review.vy.post(f"{A}/meetings/{review.mid}/tasks", json={"title": "X", "evidence": [{"segment_id": seg}]})
    assert r.status_code == 403  # a participant, after confirm


def test_a_task_in_notion_is_changed_there(review, notion):
    host, mid = review.host, review.mid
    review.confirm()
    url = f"{A}/meetings/{mid}/tasks"
    for body in ({"title": "Y"}, {"status": "rejected"}, {"assignees": []}, {"deadline": None}):
        r = host.patch(f"{url}/{review.kept[0]}", json=body)
        assert r.status_code == 409 and r.json()["error"]["message"] == "the task is in Notion: change it there"
    r = host.patch(f"{url}/{review.rejected}", json={"status": "approved"})  # not in Notion, but confirmed
    assert r.status_code == 409 and r.json()["error"]["message"] == "the meeting is confirmed and read-only"
    seg = host.get(f"{A}/meetings/{mid}/transcript").json()["segments"][0]["segment_id"]
    r = host.post(url, json={"title": "Missed", "evidence": [{"segment_id": seg}]})
    assert r.status_code == 409 and "add missed work in Notion" in r.json()["error"]["message"]
    assert review.vy.patch(f"{url}/{review.kept[0]}", json={"title": "Y"}).status_code == 403


def test_transcript_text_stays_editable_after_confirm(review, notion):
    host, mid = review.host, review.mid
    review.confirm()
    task = host.get(f"{A}/meetings/{mid}/tasks/{review.kept[0]}").json()
    ev = task["evidence"][0]
    url = f"{A}/meetings/{mid}/segments/{ev['segment_id']}"
    r = host.patch(url, json={"text": f"Sửa chính tả: {ev['text']}"})
    assert r.status_code == 200 and r.json()["segment_id"] == ev["segment_id"]
    broken = host.patch(url, json={"text": "khác hẳn"})  # the quote in Notion would stop matching
    assert broken.status_code == 409 and review.kept[0] in broken.json()["error"]["details"]["task_ids"]
    assert review.vy.patch(url, json={"text": "x"}).status_code == 403
    assert len(notion.created) == len(review.kept)  # Notion is not touched (one-way, D20)


def test_only_tasks_in_notion_can_be_flagged(review, notion):
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    flag = f"{A}/me/tasks/{review.mid}/{{}}/flag"
    r = review.vy.post(flag.format(review.kept[0]), json={"reason": "wrong_deadline"})
    assert r.status_code == 409 and r.json()["error"]["message"] == "the task is not in Notion yet"
    assert review.vy.post(flag.format(review.kept[1]), json={"reason": "wrong_deadline"}).status_code == 201
    assert review.host.post(flag.format(review.kept[1]), json={"reason": "other"}).status_code == 404  # not assigned
    assert review.host.post(flag.format(review.rejected), json={"reason": "other"}).status_code == 404


def test_retry_endpoint(review, notion):
    host, url = review.host, f"{A}/meetings/{review.mid}/export/notion/retry"
    r = host.post(url)
    assert r.status_code == 409 and r.json()["error"]["details"] == {"export_state": None}  # not confirmed
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    assert review.vy.post(url).status_code == 403
    notion.fail.clear()
    notion.created.clear()
    r = host.post(url)
    assert r.status_code == 202 and r.json()["export_state"] == "pending"
    review.app.state.jobs.wait_idle()
    assert notion.created == [review.key(review.kept[0])] and review.export.state == "done"
    r = host.post(url)
    assert r.status_code == 409 and r.json()["error"]["details"] == {"export_state": "done"}
    review.app.state.jobs.notion = None  # NOTION_MODE=off
    assert "NOTION_MODE=off" in host.post(url).json()["error"]["message"]


def test_retry_turns_a_fake_export_into_a_real_one(review):
    review.confirm()
    url = f"{A}/meetings/{review.mid}/export/notion/retry"
    assert review.host.post(url).status_code == 409  # still the fake client: nothing new to do
    real = review.app.state.jobs.notion = Notion()
    assert review.host.post(url).status_code == 202
    review.app.state.jobs.wait_idle()
    assert len(real.created) == len(review.kept) and review.export.state == "done"


def test_one_run_at_a_time(review, notion, monkeypatch, capsys):
    """The command line and the app's Retry never export the same meeting at once (they would create pages twice)."""
    monkeypatch.setattr(export_notion, "get_settings", lambda: review.app.state.settings)
    monkeypatch.setattr(export_notion, "make_client", lambda cfg: notion)
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    db, url = review.app.state.db, f"{A}/meetings/{review.mid}/export/notion/retry"
    with db.session() as s:
        assert export_notion.claim(s, review.mid)  # a run on the host machine holds it
    with db.session() as s:
        assert not export_notion.claim(s, review.mid) and not export_notion.claim(s, review.mid, ("partial",))
    r = review.host.post(url)
    assert r.status_code == 409 and r.json()["error"]["message"] == "the export is already queued or running"
    assert export_notion.main([review.mid]) == 1 and "queued or running" in capsys.readouterr().err
    assert notion.lookups == 1  # only the confirm's run talked to Notion
    with db.session() as s:  # confirmed before this feature: no row yet, the first claim adds it
        s.delete(s.get(NotionExport, review.mid))
    with db.session() as s:
        assert export_notion.claim(s, review.mid) and not export_notion.claim(s, review.mid)
    assert review.export.state == "pending"


@pytest.mark.parametrize("state, says", [(None, "python -m backend.services.export_notion"),
                                         ("pending", "already queued or running"),
                                         ("done", "already in Notion"),
                                         ("skipped", "NOTION_EXPORT_EMAILS")])
def test_retry_says_why_it_has_nothing_to_do(review, notion, state, says):
    review.confirm()
    with review.app.state.db.session() as s:
        row = s.get(NotionExport, review.mid)
        if state is None:
            s.delete(row)
        else:
            row.state = state
    r = review.host.post(f"{A}/meetings/{review.mid}/export/notion/retry")
    assert r.status_code == 409 and says in r.json()["error"]["message"]
    assert r.json()["error"]["details"] == {"export_state": state}


def test_retry_while_the_server_stops(review, notion, monkeypatch):
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    notion.fail.clear()
    jobs = review.app.state.jobs

    def stopping(meeting_id):
        raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(jobs, "submit_export", stopping)
    r = review.host.post(f"{A}/meetings/{review.mid}/export/notion/retry")
    assert r.status_code == 202 and r.json()["export_state"] == "pending"
    monkeypatch.undo()
    jobs.notion = notion
    jobs.recover()  # the next start
    jobs.wait_idle()
    assert review.export.state == "done"


def test_a_command_line_run_that_crashes_is_not_left_pending(review, notion, monkeypatch):
    monkeypatch.setattr(export_notion, "get_settings", lambda: review.app.state.settings)
    monkeypatch.setattr(export_notion, "make_client", lambda cfg: notion)
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()

    def crash(*_args):
        raise KeyError("detail")

    monkeypatch.setattr(export_notion, "export_meeting", crash)
    with pytest.raises(KeyError):
        export_notion.main([review.mid])
    assert (review.export.state, review.export.error) == ("failed", "internal error (KeyError)")


def test_command_line(review, notion, monkeypatch, capsys):
    monkeypatch.setattr(export_notion, "get_settings", lambda: review.app.state.settings)
    monkeypatch.setattr(export_notion, "make_client", lambda cfg: notion)
    assert export_notion.main(["mtg_missing"]) == 1 and "no such meeting" in capsys.readouterr().err
    assert export_notion.main([review.mid]) == 1 and "not confirmed" in capsys.readouterr().err
    notion.fail[review.kept[0]] = NotionError("Notion HTTP 400 validation_error")
    review.confirm()
    assert export_notion.main([review.mid]) == 1
    out = capsys.readouterr().out
    assert "partial" in out and f"{review.kept[0]}: Notion HTTP 400 validation_error" in out
    notion.fail.clear()
    assert export_notion.main([review.mid]) == 0 and f"{review.mid}: done" in capsys.readouterr().out
    monkeypatch.setattr(export_notion, "make_client", lambda cfg: None)
    assert export_notion.main([review.mid]) == 1 and "NOTION_MODE=off" in capsys.readouterr().err


# ---- tables ----
def test_table_rules(review, notion):
    review.confirm()
    c = sqlite3.connect(review.app.state.settings.data_dir / "meetingone.db")
    for sql in ("UPDATE notion_exports SET state = 'sent'", "UPDATE notion_task_pages SET exported_at = NULL"):
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(sql)
    c.close()


def test_downgrade_removes_the_tables(tmp_path):
    from alembic import command
    from alembic.config import Config
    db = tmp_path / "a.db"
    url = f"sqlite:///{db.as_posix()}"
    upgrade(url)
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)

    def tables():
        c = sqlite3.connect(db)
        try:
            return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE name LIKE 'notion_%'")}
        finally:
            c.close()

    assert {"notion_exports", "notion_task_pages"} <= tables()
    command.downgrade(cfg, "0007")
    assert tables() == set()


def test_flag_resolution_resolved_0010(review, notion):
    """0010 rebuilds task_flags so `resolved` passes its CHECK; going back turns it into `kept` (history kept)."""
    from alembic import command
    from alembic.config import Config

    review.confirm()
    review.vy.post(f"{A}/me/tasks/{review.mid}/{review.kept[0]}/flag", json={"reason": "other", "note": "n"})
    fid = review.host.get(f"{A}/flags").json()["items"][0]["flag_id"]
    assert review.host.post(f"{A}/flags/{fid}/resolve", json={"reply": "ok"}).status_code == 200
    db = review.app.state.settings.data_dir / "meetingone.db"
    c = sqlite3.connect(db)
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE task_flags SET resolution = 'fixed'")
    c.close()
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db.as_posix()}")
    command.downgrade(cfg, "0009")
    c = sqlite3.connect(db)
    assert c.execute("SELECT resolution, reply, note FROM task_flags").fetchall() == [("kept", "ok", "n")]
    idx = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'task_flags'")}
    assert {"task_flags_open", "task_flags_meeting"} <= idx
    c.close()
    command.upgrade(cfg, "head")
