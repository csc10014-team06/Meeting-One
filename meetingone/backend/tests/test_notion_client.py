"""Notion client (D20 plan 2) with a scripted HTTP session: no network, no key."""
import traceback

import pytest
import requests

from backend.services import notion
from backend.services.notion import FakeNotionClient, HttpNotionClient, NotionError, make_client
from backend.settings import Settings

TOKEN = "ntn_test_secret"
DATABASE = {"data_sources": [{"id": "ds1", "name": "Tasks"}]}


class Answer:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


class Session:
    """Gives the scripted answers in order and records the requests; an exception in the script is raised."""

    def __init__(self, *script):
        self.script, self.calls = list(script), []

    def request(self, method, url, **kw):
        self.calls.append((method, url.removeprefix(notion.API), kw))
        answer = self.script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def make(*script, version="2026-03-11", token=TOKEN):
    session, waits = Session(*script), []
    client = HttpNotionClient(token, "db1", version, session=session, sleep=waits.append)
    return client, session, waits


def row(page_id, key):
    return {"id": page_id, "url": f"https://notion.so/{page_id}",
            "properties": {"MeetingOne ID": {"rich_text": [{"plain_text": key}]}}}


def limited(after="7"):
    return Answer(429, {"code": "rate_limited", "message": "slow down"}, {"Retry-After": after})


def long_waits(waits):
    return [w for w in waits if w >= 1]  # without the pause between two requests


def props(**change):
    base = dict(meeting_id="mtg_1", task_id="task_0001", title="Viết báo cáo", assignees=["Long"],
                deadline="2026-12-20T23:59", timezone="Asia/Ho_Chi_Minh", deadline_text="trước thứ hai",
                meeting="Họp nhóm (2026-12-13)", project="CS252", evidence=[("seg_0012", "Long viết báo cáo nhé")],
                confidence=0.8, base_url="https://app.example")
    return notion.page_properties(**{**base, **change})


def names(p):
    return [o["name"] for o in p["Assignees"]["multi_select"]]


# ---- HTTP ----
def test_existing_pages_asks_once_per_meeting_and_follows_the_cursor():
    client, http, _ = make(Answer(body=DATABASE),
                           Answer(body={"results": [row("p1", "mtg_1/task_0001")], "has_more": True, "next_cursor": "c2"}),
                           Answer(body={"results": [row("p2", "mtg_1/task_0002")], "has_more": False,
                                        "next_cursor": None}))
    found = client.existing_pages("mtg_1")
    assert {k: p.page_id for k, p in found.items()} == {"mtg_1/task_0001": "p1", "mtg_1/task_0002": "p2"}
    assert found["mtg_1/task_0001"].url == "https://notion.so/p1"
    assert [(c[0], c[1]) for c in http.calls] == [("GET", "/databases/db1"), ("POST", "/data_sources/ds1/query"),
                                                  ("POST", "/data_sources/ds1/query")]
    assert http.calls[1][2]["json"]["filter"] == {"property": "MeetingOne ID", "rich_text": {"starts_with": "mtg_1/"}}
    assert http.calls[2][2]["json"]["start_cursor"] == "c2"
    assert http.calls[0][2]["headers"] == {"Authorization": f"Bearer {TOKEN}", "Notion-Version": "2026-03-11"}
    assert all(c[2]["timeout"] == 20 for c in http.calls)
    assert http.calls[1][2]["params"] is None


def test_newest_version_asks_for_the_id_property():
    client, http, _ = make(Answer(body=DATABASE), Answer(body={"results": []}), version="2026-12-01")
    assert client.existing_pages("mtg_1") == {}
    assert http.calls[1][2]["params"] == {"filter_properties": "MeetingOne ID"}


def test_rows_without_the_id_property_stop_the_export():
    """Treating them as unknown would create every page a second time."""
    client, _, _ = make(Answer(body=DATABASE), Answer(body={"results": [{"id": "p1", "properties": {}}]}))
    with pytest.raises(NotionError, match="MeetingOne ID") as e:
        client.existing_pages("mtg_1")
    assert e.value.stop


def test_create_page_in_the_data_source():
    client, http, _ = make(Answer(body=DATABASE), Answer(body={"id": "p9", "url": "https://notion.so/p9"}),
                           Answer(body={"id": "p10", "url": None}))
    assert client.create_page({"Name": 1}, [{"type": "quote"}]) == notion.Page("p9", "https://notion.so/p9")
    client.create_page({}, [])
    assert http.calls[1][:2] == ("POST", "/pages")
    assert http.calls[1][2]["json"] == {"parent": {"type": "data_source_id", "data_source_id": "ds1"},
                                        "properties": {"Name": 1}, "children": [{"type": "quote"}]}
    assert len(http.calls) == 3  # the data source is looked up once


@pytest.mark.parametrize("database, message", [({"id": "db1"}, "2025-09-03"), ({"data_sources": []}, "found 0"),
                                               ({"data_sources": [{"id": "a"}, {"id": "b"}]}, "found 2")])
def test_database_must_have_one_data_source(database, message):
    client, _, _ = make(Answer(body=database))
    with pytest.raises(NotionError, match=message) as e:
        client.create_page({}, [])
    assert e.value.stop


def test_rate_limit_waits_as_asked_then_succeeds():
    client, _, waits = make(Answer(body=DATABASE), limited(), Answer(529, {"code": "service_overload"}),
                            Answer(body={"id": "p1"}))
    assert client.create_page({}, []).page_id == "p1"
    assert long_waits(waits) == [7, 4]


def test_rate_limit_gives_up_after_three_retries():
    client, http, waits = make(Answer(body=DATABASE), *[limited("1")] * 4)
    with pytest.raises(NotionError, match="429 rate_limited") as e:
        client.create_page({}, [])
    assert e.value.stop and len(http.calls) == 5 and len(long_waits(waits)) == 3


def test_a_very_long_wait_is_reported_instead():
    client, http, waits = make(Answer(body=DATABASE), limited("3600"))
    with pytest.raises(NotionError, match="429"):
        client.create_page({}, [])
    assert len(http.calls) == 2 and long_waits(waits) == []


@pytest.mark.parametrize("problem", [requests.Timeout("slow"), Answer(503, {"code": "service_unavailable"})])
def test_reads_are_retried_but_a_create_is_not(problem):
    """The page may exist although the answer was lost: the next export looks for it first."""
    client, http, _ = make(problem, Answer(body=DATABASE), problem)
    with pytest.raises(NotionError) as e:
        client.create_page({}, [])
    assert [c[1] for c in http.calls] == ["/databases/db1", "/databases/db1", "/pages"]
    assert not e.value.stop  # the next task may work


@pytest.mark.parametrize("status, stop", [(400, False), (401, True), (403, True), (404, True)])
def test_errors_that_stop_the_whole_export(status, stop):
    client, _, _ = make(Answer(body=DATABASE), Answer(status, {"code": "some_code", "message": "a\n reason"}))
    with pytest.raises(NotionError, match=f"Notion HTTP {status} some_code: a reason") as e:
        client.create_page({}, [])
    assert e.value.stop is stop


@pytest.mark.parametrize("problem", [
    Answer(401, {"code": "unauthorized", "message": f"bad token {TOKEN}"}), Answer(502), Answer(200),
    Answer(401, {"message": "x" * 190 + TOKEN}),  # cut in the middle of the token
    requests.exceptions.InvalidHeader(f"Invalid header value: 'Bearer {TOKEN}'"),
    requests.ConnectionError(f"Bearer {TOKEN}"), requests.Timeout(TOKEN)])
def test_the_token_is_never_in_an_error(problem):
    client, _, _ = make(Answer(body=DATABASE), problem)
    with pytest.raises(NotionError) as e:
        client.create_page({}, [])
    assert TOKEN[:8] not in str(e.value)
    assert TOKEN not in "".join(traceback.format_exception(type(e.value), e.value, e.value.__traceback__))  # the log


def test_missing_keys_are_named():
    client, http, _ = make(token="")
    with pytest.raises(NotionError, match="NOTION_TOKEN"):
        client.existing_pages("mtg_1")
    assert http.calls == []


# ---- settings ----
def test_mode_chooses_the_client():
    keys = {"notion_token": TOKEN, "notion_database_id": "db1"}
    assert make_client(Settings(notion_mode="off", **keys)) is None
    assert isinstance(make_client(Settings(notion_mode="fake", **keys)), FakeNotionClient)
    assert isinstance(make_client(Settings(notion_mode="real")), HttpNotionClient)
    assert isinstance(make_client(Settings(**keys)), HttpNotionClient)
    assert isinstance(make_client(Settings()), FakeNotionClient)
    assert isinstance(make_client(Settings(notion_token=TOKEN)), FakeNotionClient)


def test_settings_from_env(tmp_path, monkeypatch):
    for k, v in {"NOTION_MODE": "Real", "NOTION_TOKEN": f" {TOKEN} ", "NOTION_DATABASE_ID": "db1", "NOTION_VERSION": "",
                 "NOTION_EXPORT_EMAILS": " Long@B.vn, ,vy@b.vn", "APP_BASE_URL": "", "SHARE_URL": "https://mo.example/"
                 }.items():
        monkeypatch.setenv(k, v)
    s = Settings.from_env(tmp_path / "missing.env")
    assert (s.notion_mode, s.notion_token, s.notion_database_id, s.notion_version) == ("real", TOKEN, "db1", "2026-03-11")
    assert s.notion_export_emails == {"long@b.vn", "vy@b.vn"}
    assert s.link_base_url == "https://mo.example"
    assert TOKEN not in repr(s)
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:3000")
    assert Settings.from_env(tmp_path / "missing.env").link_base_url == "http://localhost:3000"
    assert Settings().link_base_url == "http://127.0.0.1:8000"
    monkeypatch.setenv("NOTION_MODE", "maybe")
    with pytest.raises(ValueError, match="NOTION_MODE"):
        Settings.from_env(tmp_path / "missing.env")


# ---- page content ----
def test_page_properties():
    p = props()
    assert p["Name"]["title"][0]["text"]["content"] == "Viết báo cáo"
    assert p["Deadline"] == {"date": {"start": "2026-12-20T23:59:00", "time_zone": "Asia/Ho_Chi_Minh"}}
    assert p["Deadline text"]["rich_text"][0]["text"]["content"] == "trước thứ hai"
    assert p["Project"] == {"select": {"name": "CS252"}} and p["Confidence"] == {"number": 0.8}
    assert p["Evidence"]["rich_text"][0]["text"]["content"] == 'seg_0012: "Long viết báo cáo nhé"'
    assert p["MeetingOne link"] == {"url": "https://app.example/meetings/mtg_1?tab=tasks&task=task_0001"}
    assert p["MeetingOne ID"]["rich_text"][0]["text"]["content"] == "mtg_1/task_0001"
    assert "Status" not in p  # Notion owns it


def test_unknown_values_are_left_out():
    p = props(deadline=None, deadline_text=None, project=None, confidence=None, assignees=[])
    assert not {"Deadline", "Deadline text", "Project", "Confidence"} & set(p)
    assert names(p) == []
    assert props(confidence=0.0)["Confidence"] == {"number": 0.0}


def test_option_names_have_no_comma_and_stay_distinct():
    assert names(props(assignees=["Lê, Phi  Truyền", "N.Nhật", "M.Nhật"])) == ["Lê Phi Truyền", "N.Nhật", "M.Nhật"]
    assert names(props(assignees=["An", "an", "An"])) == ["An", "an (2)", "An (3)"]
    long = names(props(assignees=["x" * 150, "x" * 150]))
    assert [len(n) for n in long] == [100, 100] and long[0] != long[1]
    assert props(project="A, B")["Project"]["select"]["name"] == "A B"


def test_long_text_is_split_or_cut():
    p = props(title="t" * 2500, evidence=[("seg_0001", "q" * 4500)])
    assert [len(x["text"]["content"]) for x in p["Name"]["title"]] == [2000]
    parts = [x["text"]["content"] for x in p["Evidence"]["rich_text"]]
    assert max(map(len, parts)) == 2000 and "".join(parts) == 'seg_0001: "' + "q" * 4500 + '"'
    assert len(props(evidence=[("seg_0001", "q" * 300_000)])["Evidence"]["rich_text"]) == 100


def test_one_quote_block_per_evidence():
    blocks = notion.page_children([("seg_0001", "một"), ("seg_0002", "hai")])
    assert [b["type"] for b in blocks] == ["quote", "quote"]
    assert blocks[1]["quote"]["rich_text"][0]["text"]["content"] == "seg_0002: hai"
