"""Export of a confirmed meeting to its project's Trello board (D20 plan 2): trigger, states, no duplicates, retry,
restart, e-mail gate, board members, linked accounts. No network: the app's client is the fake one or the scripted one
below."""
import sqlite3
import threading

import pytest

from backend.app import create_app
from backend.db import models as m
from backend.db.models import TrelloBoard, TrelloBoardMember, TrelloCard, TrelloExport
from backend.db.session import MIGRATIONS, upgrade
from backend.services import export_trello
from backend.services.pipeline_adapter import FakeAdapter
from backend.services.trello import (
    Board,
    Card,
    FakeTrelloClient,
    Member,
    TrelloError,
    card_key,
)
from backend.settings import Settings
from backend.tests.conftest import new_client, signup
from backend.tests.test_meetings_flow import upload, voice

A = "/api/v1"


class Trello:
    """Keeps boards, members and cards like Trello would. `fail`: {task_id: error} raised when that card is created."""
    fake = False

    def __init__(self):
        self.cards, self.fields, self.created, self.lookups, self.fail = {}, {}, [], 0, {}
        self.lookup_error = self.board_error = self.member_error = None
        self.boards, self.opened, self.keys, self.on_board, self.removed = {}, [], [], {}, []
        self.add_error, self.remove_error = {}, None  # {member_id: error}; an error for every removal
        self.card_members, self.card_member_error = [], {}  # (card_id, member_id) added; {card_id: error}
        self.accounts = {"vy_t": "m-vy", "long_h": "m-long", "an_n": "m-an"}

    def find_member(self, username):
        if self.member_error:
            raise self.member_error
        return Member(self.accounts[username], username) if username in self.accounts else None

    def open_board(self, key, name):
        project_id = int(key.split("/")[1])
        self.opened.append(project_id)
        self.keys.append(key)
        if self.board_error:
            raise self.board_error
        return self.boards.setdefault(project_id, Board(f"board-{project_id}", f"https://trello.com/b/{project_id}",
                                                        f"list-{project_id}"))

    def board_members(self, board_id):
        return set(self.on_board.get(board_id, set()))

    def add_board_member(self, board_id, member_id):
        if member_id in self.add_error:
            raise self.add_error[member_id]
        self.on_board.setdefault(board_id, set()).add(member_id)

    def remove_board_member(self, board_id, member_id):
        if self.remove_error:
            raise self.remove_error
        self.removed.append(member_id)
        self.on_board.setdefault(board_id, set()).discard(member_id)

    def existing_cards(self, board_id):
        self.lookups += 1
        if self.lookup_error:
            raise self.lookup_error
        return dict(self.cards)

    def add_card_member(self, card_id, member_id):
        if card_id in self.card_member_error:
            raise self.card_member_error[card_id]
        self.card_members.append((card_id, member_id))

    def create_card(self, list_id, fields):
        key = card_key(fields["desc"])
        error = self.fail.get(key.split("/")[1])
        if error:
            raise error
        self.created.append(key)
        self.fields[key] = {**fields, "list": list_id}
        self.cards[key] = Card(f"card-{len(self.cards) + 1}", f"https://trello.com/c/{key}")
        return self.cards[key]


class Review:
    """A meeting in review in project "Library app" (owner Long, member Vy): the first task is rejected, the others
    belong to Vy. `others`: more participants who are not in the project, {name: (client, user_id)} in `people`."""

    def __init__(self, app, host, project=True, others=()):
        self.app, self.host = app, host
        signup(host, "host@b.vn", "Long")
        self.vy = vy = new_client(app)
        self.vy_id = vy_id = signup(vy, "vy@b.vn", "Vy")["user_id"]
        self.people = {}
        for name in others:
            c = new_client(app)
            self.people[name] = (c, signup(c, f"{name.lower()}@b.vn", name)["user_id"])
        voice(host)
        voice(vy)
        self.mid = upload(host, [vy_id, *(uid for _, uid in self.people.values())]).json()["meeting_id"]
        app.state.jobs.wait_idle()
        host.post(f"{A}/meetings/{self.mid}/speakers/confirm")
        app.state.jobs.wait_idle()
        self.pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [vy_id]}).json()["project_id"]
        if project:
            assert host.put(f"{A}/meetings/{self.mid}/project", json={"project_id": self.pid}).status_code == 200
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

    def retry(self):
        return self.host.post(f"{A}/meetings/{self.mid}/export/trello/retry")

    @property
    def export(self):
        with self.app.state.db.session() as s:
            return s.get(TrelloExport, self.mid)

    @property
    def cards(self):
        with self.app.state.db.session() as s:
            return {c.task_id: c for c in s.query(TrelloCard).filter_by(meeting_id=self.mid)}

    def key(self, task_id):
        return f"{self.mid}/{task_id}"


def link(c, username):
    return c.patch(f"{A}/me", json={"trello_username": username})


@pytest.fixture
def review(app, client):
    return Review(app, client)


@pytest.fixture
def trello(app):
    app.state.jobs.trello = Trello()
    return app.state.jobs.trello


def test_confirm_exports_the_approved_tasks_with_the_fake_client(review):
    assert review.export is None
    assert review.confirm()["review_state"] == "confirmed"
    assert (review.export.state, review.export.error) == ("fake", None)
    assert set(review.cards) == set(review.kept)  # the rejected task stays out
    assert all(c.card_id.startswith("fake-") and c.exported_at and "trello.example" in c.url
               for c in review.cards.values())
    sent = {card_key(f["desc"]): f for _, f in review.app.state.jobs.trello.created}
    task = next(t for t in review.host.get(f"{A}/meetings/{review.mid}/tasks").json()["tasks"]
                if t["task_id"] == review.kept[0])
    card = sent[review.key(task["task_id"])]
    assert card["name"] == task["title"] and "**Người phụ trách:** Vy" in card["desc"]
    assert task["evidence"][0]["quote"] in card["desc"]
    assert f"(http://127.0.0.1:8000/meetings/{review.mid}?" in card["desc"]


def test_the_card(review, trello):
    """In "Cần làm", the linked assignee as card member, deadline in UTC; the rest of the task in the description."""
    assert link(review.vy, "vy_t").status_code == 200
    host = review.host
    url = f"{A}/meetings/{review.mid}/tasks"
    host.patch(f"{url}/{review.kept[0]}", json={"deadline": "2026-12-20T23:59", "deadline_text": "trước thứ hai"})
    host.patch(f"{url}/{review.kept[1]}", json={"deadline": None, "deadline_text": "tuần sau"})
    review.confirm()
    first, second = trello.fields[review.key(review.kept[0])], trello.fields[review.key(review.kept[1])]
    assert first["list"] == f"list-{review.pid}" and first["idMembers"] == "m-vy"
    assert first["due"] == "2026-12-20T16:59:00.000Z"  # 23:59 in Asia/Ho_Chi_Minh
    assert '**Hạn:** 2026-12-20 23:59 (Asia/Ho_Chi_Minh) — "trước thứ hai"' in first["desc"]
    assert "due" not in second and '**Hạn:** chưa rõ — "tuần sau"' in second["desc"]  # rule 6: never guessed
    assert first["desc"].endswith(f"MeetingOne ID: {review.key(review.kept[0])}")


def test_only_project_members_with_a_linked_account_are_card_members(app, client):
    """An assignee outside the project is named on the card but is not put on the project's private board."""
    app.state.jobs.trello = trello = Trello()
    review = Review(app, client, others=["An"])
    an, an_id = review.people["An"]
    assert link(an, "an_n").status_code == 200
    r = review.host.patch(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}",
                          json={"assignees": [{"user_id": review.vy_id}, {"user_id": an_id}]})
    assert r.status_code == 200
    review.confirm()
    card = trello.fields[review.key(review.kept[0])]
    assert "idMembers" not in card and "Vy, An" in card["desc"]  # Vy has not linked, An is not in the project
    assert trello.on_board.get(f"board-{review.pid}", set()) == set()


def test_one_board_per_project(review, trello):
    review.confirm()
    assert trello.opened == [review.pid]
    with review.app.state.db.session() as s:
        row = s.get(TrelloBoard, review.pid)
        assert (row.board_id, row.todo_list_id) == (f"board-{review.pid}", f"list-{review.pid}")
    review.export_again()
    assert trello.opened == [review.pid]  # saved: not looked for again


def test_a_meeting_in_no_project_is_skipped_until_it_has_one(app, client, trello):
    r = Review(app, client, project=False)
    assert r.confirm()["export_state"] == "skipped"
    assert r.export.error == export_trello.NO_PROJECT and trello.opened == []
    res = r.retry()
    assert res.status_code == 409 and "in no project" in res.json()["error"]["message"]
    assert r.host.put(f"{A}/meetings/{r.mid}/project", json={"project_id": r.pid}).status_code == 200
    assert r.retry().status_code == 202
    app.state.jobs.wait_idle()
    assert r.export.state == "done" and set(r.cards) == set(r.kept)


def test_a_refused_confirm_exports_nothing(review, trello):
    r = review.host.patch(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}", json={"assignees": []})
    assert r.status_code == 200
    r = review.host.post(f"{A}/meetings/{review.mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 409
    review.app.state.jobs.wait_idle()
    assert review.export is None and trello.lookups == 0


def test_a_meeting_that_is_not_confirmed_is_never_sent(review, trello):
    """Rule 1: one approved task is not enough, the host has to confirm the meeting."""
    review.host.patch(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}", json={"status": "approved"})
    review.export_again()
    assert review.export is None and trello.lookups == 0 and trello.created == []


def test_a_rolled_back_confirm_exports_nothing(review, trello):
    s = review.app.state.db.Session()
    mt = s.get(m.Meeting, review.mid)
    mt.review_state, mt.confirmed_at = "confirmed", m.now_iso()
    export_trello.request_export(s, mt, review.app.state.settings)
    s.flush()
    s.rollback()
    s.commit()
    s.close()
    review.app.state.jobs.wait_idle()
    assert review.export is None and trello.lookups == 0


def test_only_confirm_starts_an_export(review, trello):
    """A repair script that sets review_state itself sends nothing to Trello: only confirm() checked the tasks."""
    with review.app.state.db.session() as s:
        mt = s.get(m.Meeting, review.mid)
        mt.review_state, mt.confirmed_at = "confirmed", m.now_iso()
    review.app.state.jobs.wait_idle()
    assert review.export is None and trello.lookups == 0 and trello.created == []


def test_second_run_creates_nothing(review, trello):
    review.confirm()
    assert review.export.state == "done"
    assert trello.created == [review.key(t) for t in review.kept]
    review.export_again()
    assert len(trello.created) == len(review.kept) and trello.lookups == 1
    assert review.export.state == "done"


def test_a_card_already_in_trello_is_reused(review, trello):
    """The server stopped after Trello created the card and before its id was saved."""
    trello.cards[review.key(review.kept[0])] = Card("lost-card", "https://trello.com/c/lost")
    review.confirm()
    assert review.key(review.kept[0]) not in trello.created
    assert review.cards[review.kept[0]].card_id == "lost-card" and review.export.state == "done"


def test_one_task_fails_and_only_that_one_is_retried(review, trello):
    bad = review.kept[0]
    trello.fail[bad] = TrelloError("Trello HTTP 400: invalid value for desc")
    review.confirm()
    assert review.export.state == "partial"
    assert review.cards[bad].error == "Trello HTTP 400: invalid value for desc" and review.cards[bad].card_id is None
    assert len(trello.created) == len(review.kept) - 1  # the tasks after it were still sent
    trello.fail.clear()
    trello.created.clear()
    review.export_again()
    assert trello.created == [review.key(bad)]
    assert review.export.state == "done" and review.cards[bad].error is None


def test_an_unreadable_deadline_fails_only_the_tasks_with_a_deadline(review, trello):
    with review.app.state.db.session() as s:
        s.get(m.Meeting, review.mid).timezone = "Mars/Olympus"
        for i, tid in enumerate(review.kept):
            s.get(m.Task, (review.mid, tid)).deadline = "2026-12-20T23:59" if i == 0 else None
    review.confirm()
    assert review.export.state == "partial" and "Mars/Olympus" in review.cards[review.kept[0]].error
    assert trello.created == [review.key(t) for t in review.kept[1:]]  # the others were still sent


def test_an_error_that_hits_every_task_stops_the_export(review, trello):
    trello.fail[review.kept[1]] = TrelloError("Trello HTTP 401: invalid token", stop=True)
    review.confirm()
    assert review.export.state == "partial"
    assert trello.created == [review.key(review.kept[0])]
    assert {t for t, c in review.cards.items() if c.error} == set(review.kept[1:])


@pytest.mark.parametrize("where", ["lookup_error", "board_error"])
def test_trello_not_reachable(review, trello, where):
    setattr(trello, where, TrelloError("cannot reach Trello (ConnectionError)", stop=True))
    review.confirm()
    assert (review.export.state, review.export.error) == ("failed", "cannot reach Trello (ConnectionError)")
    assert trello.created == []  # without the lookup a card could be created twice
    setattr(trello, where, None)
    review.export_again()
    assert (review.export.state, review.export.error) == ("done", None)


def test_a_bug_marks_the_export_failed(review, trello):
    trello.lookup_error = KeyError("secret detail")
    review.confirm()
    assert (review.export.state, review.export.error) == ("failed", "internal error (KeyError)")


def test_a_pending_export_of_a_meeting_no_longer_confirmed_is_not_left_pending(review, trello):
    review.confirm()
    with review.app.state.db.session() as s:
        s.get(TrelloExport, review.mid).state = "pending"
        mt = s.get(m.Meeting, review.mid)
        mt.review_state, mt.confirmed_at = "in_review", None
    review.export_again()
    assert review.export.state == "failed" and "not confirmed" in review.export.error


def test_a_database_error_while_marking_failed_does_not_crash_the_worker(review, trello, monkeypatch, caplog):
    trello.lookup_error = KeyError("bug")

    def broken(*_a, **_k):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(export_trello, "mark_failed", broken)
    review.confirm()  # wait_idle returns: the job ended and was logged instead of raising
    assert "could not be marked failed" in caplog.text
    assert review.export.state == "pending"  # recover() takes it again at the next start


def test_a_fake_export_can_be_done_for_real_later(review):
    review.confirm()
    assert review.export.state == "fake"
    with review.app.state.db.session() as s:  # the fake client stores no board
        assert s.get(TrelloBoard, review.pid) is None
    real = review.app.state.jobs.trello = Trello()
    review.export_again()
    assert len(real.created) == len(review.kept) and review.export.state == "done"
    assert not any(c.card_id.startswith("fake-") for c in review.cards.values())
    with review.app.state.db.session() as s:
        assert s.get(TrelloBoard, review.pid).board_id == f"board-{review.pid}"


def test_restart_continues_a_pending_export(review, trello, settings):
    review.confirm()
    first = review.kept[0]
    with review.app.state.db.session() as s:  # as if the server stopped after the first task
        s.get(TrelloExport, review.mid).state = "pending"
        for tid in review.kept[1:]:
            s.delete(s.get(TrelloCard, (review.mid, tid)))
    for tid in review.kept[2:]:
        del trello.cards[review.key(tid)]
    trello.created.clear()
    again = create_app(settings, FakeAdapter(delay=0))
    again.state.jobs.trello = trello
    again.state.jobs.recover()
    again.state.jobs.wait_idle()
    assert trello.created == [review.key(t) for t in review.kept[2:]]
    assert review.export.state == "done" and set(review.cards) == {first, *review.kept[1:]}


def test_a_task_deleted_during_the_export_does_not_leave_it_pending(review, trello):
    create = trello.create_card

    def create_and_delete(list_id, fields):
        card = create(list_id, fields)
        with review.app.state.db.session() as s:
            s.delete(s.get(m.Task, (review.mid, review.kept[0])))
        return card

    trello.create_card = create_and_delete
    review.confirm()
    assert trello.created == [review.key(review.kept[0])] and review.export.state == "failed"
    trello.create_card = create
    review.export_again()
    assert review.export.state == "done" and set(review.cards) == set(review.kept[1:])


@pytest.mark.parametrize("change, warned", [({}, True), ({"signup_open": False}, False),
                                            ({"trello_export_emails": frozenset({"host@b.vn"})}, False)])
def test_start_up_warns_when_anyone_could_write_to_trello(app, trello, caplog, change, warned):
    for k, v in change.items():
        setattr(app.state.settings, k, v)
    upgrade(app.state.settings.db_url)
    app.state.jobs.recover()
    assert ("TRELLO_EXPORT_EMAILS is empty" in caplog.text) is warned


def test_export_does_not_wait_for_a_long_recording(review, trello):
    release = threading.Event()
    blocked = review.app.state.jobs.pool.submit(release.wait, 20)
    try:
        review.confirm(wait=False)
        review.app.state.jobs.submit_export(review.mid).result(timeout=10)
        assert review.export.state == "done" and not blocked.done()
    finally:
        release.set()


def test_deleting_the_meeting_removes_its_rows(review, trello):
    review.confirm()
    assert review.host.delete(f"{A}/meetings/{review.mid}").status_code == 204
    assert review.export is None and review.cards == {}
    review.export_again()  # a late job for a deleted meeting ends quietly
    assert review.export is None


@pytest.mark.parametrize("change, state", [
    ({"trello_mode": "off"}, None),
    ({"trello_export_emails": frozenset({"someone@else.vn"})}, "skipped"),
    ({"trello_export_emails": frozenset({"host@b.vn"})}, "fake")])
def test_who_may_export(tmp_path, change, state):
    from fastapi.testclient import TestClient
    app = create_app(Settings(data_dir=tmp_path / "var", env_file=tmp_path / "missing.env", fake_delay=0, **change),
                     FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        r = Review(app, c)
        assert r.confirm()["review_state"] == "confirmed"  # the confirm itself never depends on Trello
        assert (r.export.state if r.export else None) == state
        assert bool(r.cards) is (state == "fake")


# ---- linked accounts and board members ----
def test_link_a_trello_account(review, trello, app):
    vy = review.vy
    r = link(vy, " @Vy_T ")
    assert r.status_code == 200 and r.json()["trello_username"] == "vy_t"
    assert vy.get(f"{A}/me").json()["trello_username"] == "vy_t"
    for name, status in [("x!", 422), ("abc\n", 422), ("no_such_person", 422)]:
        res = link(vy, name)
        assert res.status_code == status and res.json()["error"]["details"]["field"] == "trello_username"
    other = new_client(app)
    signup(other, "an@b.vn", "An")
    assert link(other, "vy_t").status_code == 409  # one MeetingOne account per Trello account
    trello.member_error = TrelloError("Trello HTTP 401: invalid key abc", stop=True)
    res = link(other, "an_n")
    assert res.status_code == 502 and "abc" not in res.text  # the server's setup is not shown to members
    assert vy.get(f"{A}/me").json()["trello_username"] == "vy_t"
    r = link(vy, None)
    assert r.status_code == 200 and r.json()["trello_username"] is None
    review.app.state.jobs.trello = None  # TRELLO_MODE=off
    assert link(vy, "vy_t").status_code == 409
    assert link(vy, "").status_code == 200  # unlinking always works


def test_board_members_follow_the_project(review, trello, app):
    """Linked members are put on the project's board when it is made; leaving the project or unlinking takes them off;
    people added to the board by hand stay."""
    assert link(review.host, "long_h").status_code == 200
    assert link(review.vy, "vy_t").status_code == 200
    review.confirm()
    board = f"board-{review.pid}"
    assert trello.on_board[board] == {"m-long", "m-vy"}
    trello.on_board[board].add("m-teacher")  # added by hand in Trello
    an = new_client(app)
    an_id = signup(an, "an@b.vn", "An")["user_id"]
    assert link(an, "an_n").status_code == 200
    assert review.host.post(f"{A}/projects/{review.pid}/members", json={"user_id": an_id}).status_code == 201
    app.state.jobs.wait_idle()
    assert "m-an" in trello.on_board[board]
    assert review.host.delete(f"{A}/projects/{review.pid}/members/{review.vy_id}").status_code == 200
    assert link(an, None).status_code == 200
    app.state.jobs.wait_idle()
    assert trello.on_board[board] == {"m-long", "m-teacher"} and sorted(trello.removed) == ["m-an", "m-vy"]
    with app.state.db.session() as s:
        assert {r.member_id for r in s.query(TrelloBoardMember)} == {"m-long"}


def test_a_member_added_by_hand_is_never_removed(review, trello):
    """Vy was on the board before the app made her a member: the app does not track her, so it never removes her."""
    assert link(review.vy, "vy_t").status_code == 200
    trello.boards[review.pid] = Board(f"board-{review.pid}", "u", f"list-{review.pid}")
    trello.on_board[f"board-{review.pid}"] = {"m-vy"}
    review.confirm()
    assert trello.fields[review.key(review.kept[0])]["idMembers"] == "m-vy"  # on the board, so on her cards
    assert review.host.delete(f"{A}/projects/{review.pid}/members/{review.vy_id}").status_code == 200
    review.app.state.jobs.wait_idle()
    assert trello.removed == [] and "m-vy" in trello.on_board[f"board-{review.pid}"]


def test_an_add_trello_refuses_leaves_only_that_person_off(review, trello):
    """A closed Trello account: the person is not put on the cards, the rest of the export goes on."""
    assert link(review.host, "long_h").status_code == 200
    assert link(review.vy, "vy_t").status_code == 200
    trello.add_error["m-vy"] = TrelloError("Trello HTTP 404: member not found", stop=True, status=404)
    review.confirm()
    assert review.export.state == "done" and trello.on_board[f"board-{review.pid}"] == {"m-long"}
    assert all("idMembers" not in f for f in trello.fields.values())  # Vy is not on the board
    with review.app.state.db.session() as s:
        assert {r.member_id for r in s.query(TrelloBoardMember)} == {"m-long"}


def test_a_failed_removal_stops_the_export(review, trello, app):
    """Someone who left the project must not see new cards: the export waits until the removal works."""
    assert link(review.vy, "vy_t").status_code == 200
    review.confirm()
    with app.state.db.session() as s:  # some cards still to send when Vy leaves
        s.get(TrelloExport, review.mid).state = "partial"
        for tid in review.kept[1:]:
            s.delete(s.get(TrelloCard, (review.mid, tid)))
    trello.cards.clear()
    trello.created.clear()
    trello.remove_error = TrelloError("Trello HTTP 500: server error")
    assert review.host.delete(f"{A}/projects/{review.pid}/members/{review.vy_id}").status_code == 200
    app.state.jobs.wait_idle()
    assert review.retry().status_code == 202
    app.state.jobs.wait_idle()
    assert (review.export.state, review.export.error) == ("partial", "Trello HTTP 500: server error")
    assert trello.created == [] and "m-vy" in trello.on_board[f"board-{review.pid}"]
    trello.remove_error = None
    assert review.retry().status_code == 202
    app.state.jobs.wait_idle()
    assert review.export.state == "done" and trello.removed == ["m-vy"]
    assert len(trello.created) == len(review.kept) - 1


def test_start_up_checks_every_board(review, trello, monkeypatch):
    """A removal queued just before the server stopped is done at the next start."""
    assert link(review.vy, "vy_t").status_code == 200
    review.confirm()
    jobs = review.app.state.jobs
    monkeypatch.setattr(jobs, "submit_sync", lambda project_id: None)  # the stop: the queued update is lost
    assert review.host.delete(f"{A}/projects/{review.pid}/members/{review.vy_id}").status_code == 200
    monkeypatch.undo()
    assert "m-vy" in trello.on_board[f"board-{review.pid}"]
    jobs.recover()  # the next start
    jobs.wait_idle()
    assert trello.removed == ["m-vy"]


def test_the_fake_client_never_touches_real_boards(review, trello):
    """Running with fake keys for a while does not forget who the app put on the real boards."""
    assert link(review.vy, "vy_t").status_code == 200
    review.confirm()
    jobs = review.app.state.jobs
    jobs.trello = FakeTrelloClient()
    assert review.host.delete(f"{A}/projects/{review.pid}/members/{review.vy_id}").status_code == 200
    jobs.wait_idle()
    with review.app.state.db.session() as s:
        assert {r.member_id for r in s.query(TrelloBoardMember)} == {"m-vy"}  # still tracked
    jobs.trello = trello
    jobs.recover()
    jobs.wait_idle()
    assert trello.removed == ["m-vy"]


def test_a_meeting_with_cards_in_trello_stays_in_its_project(review, trello):
    review.confirm()
    other = review.host.post(f"{A}/projects", json={"name": "Other"}).json()["project_id"]
    for project_id in (other, None):
        r = review.host.put(f"{A}/meetings/{review.mid}/project", json={"project_id": project_id})
        assert r.status_code == 409 and "stays in that project" in r.json()["error"]["message"]
    assert review.host.put(f"{A}/meetings/{review.mid}/project", json={"project_id": review.pid}).status_code == 200


def test_a_fake_export_does_not_pin_the_project(review):
    review.confirm()
    other = review.host.post(f"{A}/projects", json={"name": "Other"}).json()["project_id"]
    assert review.host.put(f"{A}/meetings/{review.mid}/project", json={"project_id": other}).status_code == 200


def test_each_server_has_its_own_boards(review, trello, tmp_path):
    """Boards are found by "<install id>/<project id>": another database's project 1 is not this project 1."""
    review.confirm()
    other = create_app(Settings(data_dir=tmp_path / "other", env_file=tmp_path / "missing.env", fake_delay=0),
                       FakeAdapter(delay=0))
    upgrade(other.state.settings.db_url)
    with review.app.state.db.session() as s1, other.state.db.session() as s2:
        mine, theirs = export_trello.board_key_of(s1, 1), export_trello.board_key_of(s2, 1)
        assert trello.keys == [export_trello.board_key_of(s1, review.pid)]
    assert mine != theirs and mine.endswith("/1") and len(mine.split("/")[0]) == 16


def test_linking_later_puts_people_on_their_cards(review, trello):
    """Vy links her account after the export: she is put on the cards of her tasks (only that, nothing else changes),
    once."""
    review.confirm()
    assert all("idMembers" not in f for f in trello.fields.values())
    assert link(review.vy, "vy_t").status_code == 200
    review.app.state.jobs.wait_idle()
    cards = review.cards
    assert sorted(trello.card_members) == sorted((cards[t].card_id, "m-vy") for t in review.kept)
    review.app.state.jobs.recover()  # another sync: nobody is added twice
    review.app.state.jobs.wait_idle()
    assert len(trello.card_members) == len(review.kept)


def test_someone_who_took_themselves_off_a_card_stays_off(review, trello):
    assert link(review.vy, "vy_t").status_code == 200
    review.confirm()  # the cards are made with Vy on them
    assert all(f["idMembers"] == "m-vy" for f in trello.fields.values())
    review.app.state.jobs.recover()  # Vy may have left a card by hand: the app does not put her back
    review.app.state.jobs.wait_idle()
    assert trello.card_members == []


def test_only_assignees_on_the_board_are_added_to_cards(app, client):
    app.state.jobs.trello = trello = Trello()
    review = Review(app, client, others=["An"])
    an, an_id = review.people["An"]
    review.host.patch(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}",
                      json={"assignees": [{"user_id": review.vy_id}, {"user_id": an_id}]})
    review.confirm()
    assert link(an, "an_n").status_code == 200  # An is not in the project: not on its board, not on its cards
    assert link(review.vy, "vy_t").status_code == 200
    app.state.jobs.wait_idle()
    assert {m for _, m in trello.card_members} == {"m-vy"}


def test_a_card_trello_refuses_is_not_tried_again(review, trello):
    review.confirm()
    gone = review.cards[review.kept[0]].card_id
    trello.card_member_error[gone] = TrelloError("Trello HTTP 404: card not found", stop=True, status=404)
    assert link(review.vy, "vy_t").status_code == 200
    review.app.state.jobs.wait_idle()
    assert len(trello.card_members) == len(review.kept) - 1  # the other cards still got her
    del trello.card_member_error[gone]
    review.app.state.jobs.recover()
    review.app.state.jobs.wait_idle()
    assert len(trello.card_members) == len(review.kept) - 1
    # The refusal is not hidden: the host sees it on that task, the export itself stays done
    cards = review.cards
    assert "could not be added" in cards[review.kept[0]].error
    assert all(cards[t].error is None for t in review.kept[1:])
    assert review.export.state == "done"


def test_an_error_for_every_card_waits_for_the_next_sync(review, trello):
    review.confirm()
    first = review.cards[review.kept[0]].card_id
    trello.card_member_error[first] = TrelloError("Trello HTTP 429", stop=True, status=429)
    assert link(review.vy, "vy_t").status_code == 200
    review.app.state.jobs.wait_idle()
    assert trello.card_members == []  # stopped at the first card
    del trello.card_member_error[first]
    review.app.state.jobs.recover()
    review.app.state.jobs.wait_idle()
    assert len(trello.card_members) == len(review.kept)


def test_the_fake_client_puts_nobody_on_cards(review):
    review.confirm()
    assert link(review.vy, "vy_t").status_code == 200
    review.app.state.jobs.wait_idle()
    assert review.app.state.jobs.trello.card_members == []


def test_a_link_before_the_board_exists_waits_for_the_first_export(review, trello):
    assert link(review.vy, "vy_t").status_code == 200
    review.app.state.jobs.wait_idle()
    assert trello.on_board == {} and trello.opened == []  # no board yet: made at the first export
    review.confirm()
    assert trello.on_board[f"board-{review.pid}"] == {"m-vy"}


def test_an_account_linked_with_the_fake_client_is_left_out_by_the_real_one(review):
    assert link(review.vy, "vy_t").status_code == 200  # the fake client: a fake member id
    real = review.app.state.jobs.trello = Trello()
    review.confirm()
    assert real.on_board.get(f"board-{review.pid}", set()) == set()
    assert all("idMembers" not in f for f in real.fields.values()) and review.export.state == "done"


# ---- API (contract 0.4.0) ----
def test_the_api_shows_the_export(review, trello):
    m0 = review.confirm(wait=False)
    assert m0["export_state"] == "pending" and m0["export_error"] is None
    review.app.state.jobs.wait_idle()
    mt = review.host.get(f"{A}/meetings/{review.mid}").json()
    assert (mt["export_state"], mt["export_error"]) == ("done", None)
    tasks = {t["task_id"]: t for t in review.host.get(f"{A}/meetings/{review.mid}/tasks").json()["tasks"]}
    kept = tasks[review.kept[0]]
    assert kept["trello_url"] == f"https://trello.com/c/{review.key(review.kept[0])}" and kept["exported_at"]
    assert kept["export_error"] is None
    assert (tasks[review.rejected]["trello_url"], tasks[review.rejected]["exported_at"]) == (None, None)
    vy_items = review.vy.get(f"{A}/me/tasks").json()["items"]
    assert {x["task_id"] for x in vy_items if x["trello_url"]} == set(review.kept)


def test_fake_cards_have_no_link(review):
    review.confirm()
    t = review.host.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert t["exported_at"] and t["trello_url"] is None  # the UI says "Xuất thử" (D07)
    assert review.host.get(f"{A}/meetings/{review.mid}").json()["export_state"] == "fake"


def test_a_failed_task_shows_why(review, trello):
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value for name")
    review.confirm()
    t = review.host.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert (t["exported_at"], t["trello_url"]) == (None, None)
    assert t["export_error"] == "Trello HTTP 400: invalid value for name"
    trello.lookup_error = TrelloError("cannot reach Trello (ConnectionError)", stop=True)
    assert review.retry().status_code == 202
    review.app.state.jobs.wait_idle()
    mt = review.host.get(f"{A}/meetings/{review.mid}").json()
    assert (mt["export_state"], mt["export_error"]) == ("partial", "cannot reach Trello (ConnectionError)")


def test_project_counts_only_tasks_in_trello(review, trello):
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()
    ov = review.vy.get(f"{A}/projects/{review.pid}/overview").json()
    n = len(review.kept)
    assert (ov["project"]["stats"]["tasks"], ov["project"]["stats"]["exported"]) == (n, n - 1)
    vy = next(x for x in ov["by_member"] if x["user_id"] == review.vy_id)
    assert (vy["total"], vy["exported"]) == (n, n - 1)


def test_only_the_host_sees_why_the_export_failed(review, trello):
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value for idMembers")
    review.confirm()
    host_task = review.host.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert host_task["export_error"] == "Trello HTTP 400: invalid value for idMembers"
    vy_task = review.vy.get(f"{A}/meetings/{review.mid}/tasks/{review.kept[0]}").json()
    assert vy_task["export_error"] is None and vy_task["exported_at"] is None
    assert all(x["export_error"] is None for x in review.vy.get(f"{A}/meetings/{review.mid}/tasks").json()["tasks"])
    assert all(x["export_error"] is None for x in review.vy.get(f"{A}/me/tasks").json()["items"])
    trello.lookup_error = TrelloError("TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_WORKSPACE_ID must be set", stop=True)
    review.retry()
    review.app.state.jobs.wait_idle()
    assert "TRELLO_TOKEN" in review.host.get(f"{A}/meetings/{review.mid}").json()["export_error"]
    assert review.vy.get(f"{A}/meetings/{review.mid}").json()["export_error"] is None


def test_people_outside_the_meeting_get_nothing(review, trello, app):
    review.confirm()
    stranger = new_client(app)
    signup(stranger, "x@b.vn", "Xa")
    seg = review.host.get(f"{A}/meetings/{review.mid}/transcript").json()["segments"][0]["segment_id"]
    for method, url, body in [("post", f"/meetings/{review.mid}/export/trello/retry", None),
                              ("patch", f"/meetings/{review.mid}/segments/{seg}", {"text": "x"}),
                              ("post", f"/me/tasks/{review.mid}/{review.kept[0]}/flag", {"reason": "other"})]:
        assert getattr(stranger, method)(f"{A}{url}", **({"json": body} if body else {})).status_code == 404
    r = review.vy.post(f"{A}/meetings/{review.mid}/tasks", json={"title": "X", "evidence": [{"segment_id": seg}]})
    assert r.status_code == 403  # a participant, after confirm


def test_a_task_in_trello_is_changed_there(review, trello):
    host, mid = review.host, review.mid
    review.confirm()
    url = f"{A}/meetings/{mid}/tasks"
    for body in ({"title": "Y"}, {"status": "rejected"}, {"assignees": []}, {"deadline": None}):
        r = host.patch(f"{url}/{review.kept[0]}", json=body)
        assert r.status_code == 409 and r.json()["error"]["message"] == "the task is in Trello: change it there"
    r = host.patch(f"{url}/{review.rejected}", json={"status": "approved"})  # not in Trello, but confirmed
    assert r.status_code == 409 and r.json()["error"]["message"] == "the meeting is confirmed and read-only"
    seg = host.get(f"{A}/meetings/{mid}/transcript").json()["segments"][0]["segment_id"]
    r = host.post(url, json={"title": "Missed", "evidence": [{"segment_id": seg}]})
    assert r.status_code == 409 and "add missed work in Trello" in r.json()["error"]["message"]
    assert review.vy.patch(f"{url}/{review.kept[0]}", json={"title": "Y"}).status_code == 403


def test_transcript_text_stays_editable_after_confirm(review, trello):
    host, mid = review.host, review.mid
    review.confirm()
    task = host.get(f"{A}/meetings/{mid}/tasks/{review.kept[0]}").json()
    ev = task["evidence"][0]
    url = f"{A}/meetings/{mid}/segments/{ev['segment_id']}"
    r = host.patch(url, json={"text": f"Sửa chính tả: {ev['text']}"})
    assert r.status_code == 200 and r.json()["segment_id"] == ev["segment_id"]
    broken = host.patch(url, json={"text": "khác hẳn"})  # the quote in Trello would stop matching
    assert broken.status_code == 409 and review.kept[0] in broken.json()["error"]["details"]["task_ids"]
    assert review.vy.patch(url, json={"text": "x"}).status_code == 403
    assert len(trello.created) == len(review.kept)  # Trello is not touched (one-way, D20)


def test_only_tasks_in_trello_can_be_flagged(review, trello):
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()
    flag = f"{A}/me/tasks/{review.mid}/{{}}/flag"
    r = review.vy.post(flag.format(review.kept[0]), json={"reason": "wrong_deadline"})
    assert r.status_code == 409 and r.json()["error"]["message"] == "the task is not in Trello yet"
    assert review.vy.post(flag.format(review.kept[1]), json={"reason": "wrong_deadline"}).status_code == 201
    assert review.host.post(flag.format(review.kept[1]), json={"reason": "other"}).status_code == 404  # not assigned
    assert review.host.post(flag.format(review.rejected), json={"reason": "other"}).status_code == 404


def test_retry_endpoint(review, trello):
    r = review.retry()
    assert r.status_code == 409 and r.json()["error"]["details"] == {"export_state": None}  # not confirmed
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()
    assert review.vy.post(f"{A}/meetings/{review.mid}/export/trello/retry").status_code == 403
    trello.fail.clear()
    trello.created.clear()
    r = review.retry()
    assert r.status_code == 202 and r.json()["export_state"] == "pending"
    review.app.state.jobs.wait_idle()
    assert trello.created == [review.key(review.kept[0])] and review.export.state == "done"
    r = review.retry()
    assert r.status_code == 409 and r.json()["error"]["details"] == {"export_state": "done"}
    review.app.state.jobs.trello = None  # TRELLO_MODE=off
    assert "TRELLO_MODE=off" in review.retry().json()["error"]["message"]


def test_retry_turns_a_fake_export_into_a_real_one(review):
    review.confirm()
    assert review.retry().status_code == 409  # still the fake client: nothing new to do
    real = review.app.state.jobs.trello = Trello()
    assert review.retry().status_code == 202
    review.app.state.jobs.wait_idle()
    assert len(real.created) == len(review.kept) and review.export.state == "done"


def test_one_run_at_a_time(review, trello, monkeypatch, capsys):
    """The command line and the app's Retry never export the same meeting at once (they would create cards twice)."""
    monkeypatch.setattr(export_trello, "get_settings", lambda: review.app.state.settings)
    monkeypatch.setattr(export_trello, "make_client", lambda cfg: trello)
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()
    db = review.app.state.db
    with db.session() as s:
        assert export_trello.claim(s, review.mid)  # a run on the host machine holds it
    with db.session() as s:
        assert not export_trello.claim(s, review.mid) and not export_trello.claim(s, review.mid, ("partial",))
    r = review.retry()
    assert r.status_code == 409 and r.json()["error"]["message"] == "the export is already queued or running"
    assert export_trello.main([review.mid]) == 1 and "queued or running" in capsys.readouterr().err
    assert trello.lookups == 1  # only the confirm's run talked to Trello
    with db.session() as s:  # confirmed before this feature: no row yet, the first claim adds it
        s.delete(s.get(TrelloExport, review.mid))
    with db.session() as s:
        assert export_trello.claim(s, review.mid) and not export_trello.claim(s, review.mid)
    assert review.export.state == "pending"


@pytest.mark.parametrize("state, says", [(None, "python -m backend.services.export_trello"),
                                         ("pending", "already queued or running"),
                                         ("done", "already in Trello")])
def test_retry_says_why_it_has_nothing_to_do(review, trello, state, says):
    review.confirm()
    with review.app.state.db.session() as s:
        row = s.get(TrelloExport, review.mid)
        if state is None:
            s.delete(row)
        else:
            row.state = state
    r = review.retry()
    assert r.status_code == 409 and says in r.json()["error"]["message"]
    assert r.json()["error"]["details"] == {"export_state": state}


def test_retry_of_a_host_not_allowed_says_so(review, trello):
    review.app.state.settings.trello_export_emails = frozenset({"someone@else.vn"})
    assert review.confirm()["export_state"] == "skipped"
    r = review.retry()
    assert r.status_code == 409 and "TRELLO_EXPORT_EMAILS" in r.json()["error"]["message"]
    review.app.state.settings.trello_export_emails = frozenset({"host@b.vn"})
    assert review.retry().status_code == 202  # allowed now


def test_retry_while_the_server_stops(review, trello, monkeypatch):
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()
    trello.fail.clear()
    jobs = review.app.state.jobs

    def stopping(meeting_id):
        raise RuntimeError("cannot schedule new futures after shutdown")

    monkeypatch.setattr(jobs, "submit_export", stopping)
    r = review.retry()
    assert r.status_code == 202 and r.json()["export_state"] == "pending"
    monkeypatch.undo()
    jobs.trello = trello
    jobs.recover()  # the next start
    jobs.wait_idle()
    assert review.export.state == "done"


def test_a_command_line_run_that_crashes_is_not_left_pending(review, trello, monkeypatch):
    monkeypatch.setattr(export_trello, "get_settings", lambda: review.app.state.settings)
    monkeypatch.setattr(export_trello, "make_client", lambda cfg: trello)
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()

    def crash(*_args):
        raise KeyError("detail")

    monkeypatch.setattr(export_trello, "export_meeting", crash)
    with pytest.raises(KeyError):
        export_trello.main([review.mid])
    assert (review.export.state, review.export.error) == ("failed", "internal error (KeyError)")


def test_command_line(review, trello, monkeypatch, capsys):
    monkeypatch.setattr(export_trello, "get_settings", lambda: review.app.state.settings)
    monkeypatch.setattr(export_trello, "make_client", lambda cfg: trello)
    assert export_trello.main(["mtg_missing"]) == 1 and "no such meeting" in capsys.readouterr().err
    assert export_trello.main([review.mid]) == 1 and "not confirmed" in capsys.readouterr().err
    trello.fail[review.kept[0]] = TrelloError("Trello HTTP 400: invalid value")
    review.confirm()
    assert export_trello.main([review.mid]) == 1
    out = capsys.readouterr().out
    assert "partial" in out and f"{review.kept[0]}: Trello HTTP 400: invalid value" in out
    trello.fail.clear()
    assert export_trello.main([review.mid]) == 0 and f"{review.mid}: done" in capsys.readouterr().out
    monkeypatch.setattr(export_trello, "make_client", lambda cfg: None)
    assert export_trello.main([review.mid]) == 1 and "TRELLO_MODE=off" in capsys.readouterr().err


# ---- tables ----
def test_table_rules(review, trello):
    assert link(review.vy, "vy_t").status_code == 200
    review.confirm()
    c = sqlite3.connect(review.app.state.settings.data_dir / "meetingone.db")
    for sql in ("UPDATE trello_exports SET state = 'sent'", "UPDATE trello_cards SET exported_at = NULL",
                "UPDATE users SET trello_member_id = 'm-vy'"):  # one app account per Trello account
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
            names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE name LIKE 'trello_%'")}
            cols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
            return names, {"trello_username", "trello_member_id"} & cols
        finally:
            c.close()

    names, cols = tables()
    assert {"trello_exports", "trello_cards", "trello_boards", "trello_board_members"} <= names and len(cols) == 2
    command.downgrade(cfg, "0008")
    assert tables() == (set(), set())


def test_flag_resolution_resolved_0010(review, trello):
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
