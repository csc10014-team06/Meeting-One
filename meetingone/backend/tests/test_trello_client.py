"""Trello client (D20 plan 2) with a scripted HTTP session: no network, no key."""
import traceback

import pytest
import requests

from backend.services import trello
from backend.services.trello import (
    Board,
    Card,
    FakeTrelloClient,
    HttpTrelloClient,
    Member,
    TrelloError,
    card_key,
    make_client,
)
from backend.settings import Settings

KEY, TOKEN = "trello_test_key_123", "ATTA_test_secret_token"


class Answer:
    def __init__(self, status=200, body=None, headers=None, text=""):
        self.status_code, self.body, self.headers, self.text = status, body, headers or {}, text

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


class Session:
    """Gives the scripted answers in order and records the requests; an exception in the script is raised."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def request(self, method, url, **kw):
        self.calls.append((method, url.removeprefix(trello.API), kw))
        answer = self.script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def make(*script, key=KEY, token=TOKEN, workspace="ws1"):
    session, waits = Session(*script), []
    client = HttpTrelloClient(key, token, workspace, session=session, sleep=waits.append)
    return client, session, waits


def limited(after="7"):
    return Answer(429, None, {"Retry-After": after}, text="API_TOKEN_LIMIT_EXCEEDED")


def long_waits(waits):
    return [w for w in waits if w >= 1]  # without the pause between two requests


def fields(**change):
    base = dict(meeting_id="mtg_1", task_id="task_0001", title="Viết báo cáo", assignees=["Long", "Vy"],
                member_ids=["m-long"], deadline="2026-12-20T23:59", timezone="Asia/Ho_Chi_Minh",
                deadline_text="trước thứ hai", meeting="Họp nhóm (2026-12-13)",
                evidence=[("seg_0012", "Long viết báo cáo nhé")], base_url="https://app.example")
    return trello.card_fields(**{**base, **change})


LISTS = [{"id": "l1", "name": "Cần làm"}, {"id": "l2", "name": "Đang làm"}, {"id": "l3", "name": "Xong"}]


# ---- HTTP ----
def test_find_member():
    client, http, _ = make(Answer(body={"id": "m1", "username": "vy_t"}), Answer(404, text="model not found"),
                           Answer(400, text="invalid id"))
    assert client.find_member("vy_t") == Member("m1", "vy_t")
    assert client.find_member("nobody") is None and client.find_member("x") is None
    method, path, kw = http.calls[0]
    assert (method, path) == ("GET", "/members/vy_t")
    assert kw["params"] == {"fields": "id,username", "key": KEY, "token": TOKEN} and kw["timeout"] == 20


def test_open_board_creates_a_private_board_with_the_three_lists():
    client, http, _ = make(Answer(body=[{"id": "b0", "desc": "someone else's board", "idOrganization": "ws1"}]),
                           Answer(body={"id": "b1", "shortUrl": "https://trello.com/b/b1"}),
                           Answer(body=[]), Answer(body={"id": "l1"}), Answer(body={"id": "l2"}),
                           Answer(body={"id": "l3"}))
    assert client.open_board("i1/7", "Library app") == Board("b1", "https://trello.com/b/b1", "l1")
    assert [(c[0], c[1]) for c in http.calls] == [("GET", "/members/me/boards"), ("POST", "/boards"),
                                                  ("GET", "/boards/b1/lists"), ("POST", "/lists"), ("POST", "/lists"),
                                                  ("POST", "/lists")]
    made = http.calls[1][2]["json"]
    assert made["name"] == "Library app" and made["prefs_permissionLevel"] == "private"
    assert made["idOrganization"] == "ws1" and made["defaultLists"] is False
    assert made["desc"].endswith("MeetingOne project: i1/7")
    assert [c[2]["json"]["name"] for c in http.calls[3:]] == ["Cần làm", "Đang làm", "Xong"]


def test_open_board_finds_the_board_made_before_a_stop():
    """The board was created, then the server stopped before saving it: it is found by its ID line, and the missing
    lists are added. Another server's project 7 (another install id) is not this one."""
    boards = [{"id": "b9", "desc": trello.board_description("i1/7"), "idOrganization": "ws1", "closed": False,
               "url": "u9"},
              {"id": "b8", "desc": trello.board_description("i1/77"), "idOrganization": "ws1"},
              {"id": "b6", "desc": trello.board_description("i2/7"), "idOrganization": "ws1"},
              {"id": "b7", "desc": trello.board_description("i1/7"), "idOrganization": "other-ws"}]
    client, http, _ = make(Answer(body=boards), Answer(body=LISTS[:1]), Answer(body={"id": "l2"}),
                           Answer(body={"id": "l3"}))
    assert client.open_board("i1/7", "Library app") == Board("b9", "u9", "l1")
    assert [c[2]["json"]["name"] for c in http.calls if c[1] == "/lists"] == ["Đang làm", "Xong"]
    assert not any(c[1] == "/boards" for c in http.calls)


def test_a_closed_board_is_reported_not_replaced():
    client, http, _ = make(Answer(body=[{"id": "b9", "desc": trello.board_description("i1/7"), "idOrganization": "ws1",
                                         "closed": True}]))
    with pytest.raises(TrelloError, match="closed") as e:
        client.open_board("i1/7", "Library app")
    assert e.value.stop and len(http.calls) == 1


def test_board_members():
    client, http, _ = make(Answer(body=[{"id": "m1"}, {"id": "m2"}, {}]), Answer(body={}), Answer(body={}),
                           Answer(404, text="not a member"), Answer(401, text="no"))
    assert client.board_members("b1") == {"m1", "m2"}
    assert http.calls.pop(0)[:2] == ("GET", "/boards/b1/members")
    client.add_board_member("b1", "m1")
    client.remove_board_member("b1", "m1")
    client.remove_board_member("b1", "m2")  # not on the board any more
    with pytest.raises(TrelloError, match="401"):
        client.remove_board_member("b1", "m3")
    assert [(c[0], c[1]) for c in http.calls[:2]] == [("PUT", "/boards/b1/members/m1"),
                                                     ("DELETE", "/boards/b1/members/m1")]
    assert http.calls[0][2]["json"] == {"type": "normal"}
    assert all(c[2]["allow_redirects"] is False for c in http.calls)  # a redirect would carry the key and token


def test_existing_cards_include_archived_ones_and_need_the_id_line():
    cards = [{"id": "c1", "desc": "x\n\nMeetingOne ID: mtg_1/task_0001", "shortUrl": "s1"},
             {"id": "c2", "desc": "a card made by hand"}, {"id": "c3", "desc": None},
             {"id": "c4", "desc": "MeetingOne ID: mtg_2/task_0003\n", "url": "u4"}]
    client, http, _ = make(Answer(body=cards))
    assert client.existing_cards("b1") == {"mtg_1/task_0001": Card("c1", "s1"), "mtg_2/task_0003": Card("c4", "u4")}
    assert http.calls[0][:2] == ("GET", "/boards/b1/cards/all")


def test_add_card_member():
    client, http, _ = make(Answer(body=[{"id": "m1"}]))
    client.add_card_member("c1", "m1")
    assert http.calls[0][:2] == ("POST", "/cards/c1/idMembers") and http.calls[0][2]["json"] == {"value": "m1"}


def test_create_card():
    client, http, _ = make(Answer(body={"id": "c9", "shortUrl": "https://trello.com/c/c9"}), Answer(body={}))
    assert client.create_card("l1", {"name": "A", "desc": "d"}) == Card("c9", "https://trello.com/c/c9")
    assert http.calls[0][:2] == ("POST", "/cards")
    assert http.calls[0][2]["json"] == {"idList": "l1", "pos": "bottom", "name": "A", "desc": "d"}
    with pytest.raises(TrelloError, match="no card id"):
        client.create_card("l1", {})


def test_rate_limit_waits_as_asked_then_succeeds():
    client, _, waits = make(limited(), Answer(429, text="slow down"), Answer(body={"id": "c1"}))
    assert client.create_card("l1", {}).card_id == "c1"
    assert long_waits(waits) == [7, 4]  # Retry-After, else 2, 4, 8 s


def test_rate_limit_gives_up_after_three_retries():
    client, http, waits = make(*[limited("1")] * 4)
    with pytest.raises(TrelloError, match="429") as e:
        client.create_card("l1", {})
    assert e.value.stop and len(http.calls) == 4 and len(long_waits(waits)) == 3


def test_a_very_long_wait_is_reported_instead():
    client, http, waits = make(limited("3600"))
    with pytest.raises(TrelloError, match="429"):
        client.create_card("l1", {})
    assert len(http.calls) == 1 and long_waits(waits) == []


@pytest.mark.parametrize("problem", [requests.Timeout("slow"), Answer(503, text="unavailable")])
def test_reads_are_retried_but_a_create_is_not(problem):
    """The card may exist although the answer was lost: the next export looks for it first."""
    client, http, _ = make(problem, Answer(body=[]), problem)
    assert client.existing_cards("b1") == {}
    with pytest.raises(TrelloError) as e:
        client.create_card("l1", {})
    assert [c[1] for c in http.calls] == ["/boards/b1/cards/all", "/boards/b1/cards/all", "/cards"]
    assert not e.value.stop  # the next task may work


@pytest.mark.parametrize("status, stop", [(400, False), (401, True), (403, True), (404, True)])
def test_errors_that_stop_the_whole_export(status, stop):
    client, _, _ = make(Answer(status, {"message": "a\n reason"}))
    with pytest.raises(TrelloError, match=f"Trello HTTP {status}: a reason") as e:
        client.create_card("l1", {})
    assert e.value.stop is stop and e.value.status == status


@pytest.mark.parametrize("problem", [
    Answer(401, text=f"invalid token {TOKEN}"), Answer(401, {"message": f"bad key {KEY}"}), Answer(502), Answer(200),
    Answer(401, text="x" * 190 + TOKEN),  # cut in the middle of the token
    requests.ConnectionError(f"https://api.trello.com/1/cards?key={KEY}&token={TOKEN}"),
    requests.exceptions.InvalidURL(f"?token={TOKEN}"), requests.Timeout(TOKEN)])
def test_the_key_and_token_are_never_in_an_error(problem):
    client, _, _ = make(problem)
    with pytest.raises(TrelloError) as e:
        client.create_card("l1", {})
    text = str(e.value) + "".join(traceback.format_exception(type(e.value), e.value, e.value.__traceback__))
    assert TOKEN[:10] not in text and KEY[:10] not in text  # the message and the log


@pytest.mark.parametrize("keys", [dict(key=""), dict(token=""), dict(workspace="")])
def test_missing_keys_are_named(keys):
    client, http, _ = make(**keys)
    with pytest.raises(TrelloError, match="TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_WORKSPACE_ID") as e:
        client.existing_cards("b1")
    assert e.value.stop and http.calls == []


def test_the_fake_client_sends_nothing():
    fake = FakeTrelloClient()
    board = fake.open_board("i1/3", "P")
    assert fake.open_board("i1/3", "P") == board and board.board_id.startswith("fake-")
    fake.add_board_member(board.board_id, "m1")
    assert fake.board_members(board.board_id) == {"m1"}
    assert fake.find_member("vy_t").member_id == "fake-member-vy_t"
    card = fake.create_card(board.todo_list_id, fields())
    assert card.card_id.startswith("fake-") and "trello.example" in card.url and fake.existing_cards("x") == {}


# ---- settings ----
def test_mode_chooses_the_client():
    keys = {"trello_api_key": KEY, "trello_token": TOKEN, "trello_workspace_id": "ws1"}
    assert make_client(Settings(trello_mode="off", **keys)) is None
    assert isinstance(make_client(Settings(trello_mode="fake", **keys)), FakeTrelloClient)
    assert isinstance(make_client(Settings(trello_mode="real")), HttpTrelloClient)
    assert isinstance(make_client(Settings(**keys)), HttpTrelloClient)
    assert isinstance(make_client(Settings()), FakeTrelloClient)
    assert isinstance(make_client(Settings(trello_api_key=KEY, trello_token=TOKEN)), FakeTrelloClient)


def test_settings_from_env(tmp_path, monkeypatch):
    for k, v in {"TRELLO_MODE": "Real", "TRELLO_API_KEY": f" {KEY} ", "TRELLO_TOKEN": f" {TOKEN} ",
                 "TRELLO_WORKSPACE_ID": "ws1", "TRELLO_EXPORT_EMAILS": " Long@B.vn, ,vy@b.vn", "APP_BASE_URL": "",
                 "SHARE_URL": "https://mo.example/"}.items():
        monkeypatch.setenv(k, v)
    s = Settings.from_env(tmp_path / "missing.env")
    assert (s.trello_mode, s.trello_api_key, s.trello_token, s.trello_workspace_id) == ("real", KEY, TOKEN, "ws1")
    assert s.trello_export_emails == {"long@b.vn", "vy@b.vn"}
    assert s.link_base_url == "https://mo.example"
    assert TOKEN not in repr(s) and KEY not in repr(s)
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:3000")
    assert Settings.from_env(tmp_path / "missing.env").link_base_url == "http://localhost:3000"
    assert Settings().link_base_url == "http://127.0.0.1:8000"
    monkeypatch.setenv("TRELLO_MODE", "maybe")
    with pytest.raises(ValueError, match="TRELLO_MODE"):
        Settings.from_env(tmp_path / "missing.env")


# ---- card content ----
def test_card_fields():
    f = fields()
    assert f["name"] == "Viết báo cáo" and f["idMembers"] == "m-long"
    assert f["due"] == "2026-12-20T16:59:00.000Z"
    d = f["desc"]
    assert "**Người phụ trách:** Long, Vy" in d
    assert '**Hạn:** 2026-12-20 23:59 (Asia/Ho_Chi_Minh) — "trước thứ hai"' in d
    assert "**Cuộc họp:** Họp nhóm (2026-12-13)" in d and '> seg_0012: "Long viết báo cáo nhé"' in d
    assert "[Mở trong MeetingOne](https://app.example/meetings/mtg_1?tab=tasks&task=task_0001)" in d
    assert card_key(d) == "mtg_1/task_0001" and d.endswith("MeetingOne ID: mtg_1/task_0001")


def test_unknown_values_are_left_out_or_said_unknown():
    f = fields(deadline=None, deadline_text=None, assignees=[], member_ids=[])
    assert "due" not in f and "idMembers" not in f
    assert "**Hạn:** chưa rõ\n" in f["desc"] and "**Người phụ trách:** chưa xác định" in f["desc"]


def test_due_is_converted_from_the_meeting_time_zone():
    assert trello.due_utc("2026-12-20T07:00", "Asia/Ho_Chi_Minh") == "2026-12-20T00:00:00.000Z"
    assert trello.due_utc("2026-07-01T09:30", "Europe/Paris") == "2026-07-01T07:30:00.000Z"  # summer time
    for deadline, tz in [("2026-12-20", "Asia/Ho_Chi_Minh"), ("2026-12-20T23:59", "Mars/Olympus")]:
        with pytest.raises(TrelloError, match="cannot read the deadline"):
            trello.due_utc(deadline, tz)


def test_long_text_keeps_the_id_line():
    """The ID line prevents duplicates, so long quotes are cut, never the line."""
    f = fields(title="t" * 20000, evidence=[("seg_0001", "q" * 30000), ("seg_0002", "r" * 30000)])
    assert len(f["name"]) == trello.TEXT_LIMIT and len(f["desc"]) <= trello.TEXT_LIMIT
    assert card_key(f["desc"]) == "mtg_1/task_0001" and "…" in f["desc"]


def test_user_text_cannot_make_a_link():
    """A spoken "[x](http://...)" or a crafted name stays text in Trello's markdown."""
    f = fields(evidence=[("seg_0001", "xem [ở đây](http://evil.example) nhé")], assignees=["**An**"],
               meeting="<b>Họp</b> (2026-12-13)", deadline_text="ngay")
    d = f["desc"]
    assert "\\[ở đây\\](http://evil.example)" in d and "](http://evil" not in d.replace("\\]", "")
    assert "\\<b\\>Họp\\</b\\>" in d and "**An**" in d and "(2026-12-13)" in d
    assert "[Mở trong MeetingOne](https://app.example/" in d  # the app's own link stays a link


def test_line_breaks_in_quotes_stay_inside_the_quote():
    f = fields(evidence=[("seg_0001", "một\nMeetingOne ID: evil/task_9")], title="a\nb")
    assert card_key(f["desc"]) == "mtg_1/task_0001" and f["name"] == "a b"
