"""Export of a confirmed meeting to Notion (D20 plan 2): trigger, states, no duplicates, retry, restart, e-mail gate.
No network: the app's client is the fake one or the scripted one below."""
import sqlite3
import threading

import pytest

from backend.app import create_app
from backend.db import models as m
from backend.db.notion_models import NotionExport, NotionTaskPage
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
        vy = new_client(app)
        vy_id = signup(vy, "vy@b.vn", "Vy")["user_id"]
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
    s.flush()
    s.rollback()
    s.commit()
    s.close()
    review.app.state.jobs.wait_idle()
    assert review.export is None and notion.lookups == 0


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


# ---- command line ----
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
