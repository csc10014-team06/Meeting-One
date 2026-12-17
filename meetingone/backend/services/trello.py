"""Trello client for the one-way task export (D20 plan 2, Trello instead of Notion).

One private board per project, with the lists of the old in-app board (Cần làm / Đang làm / Xong); one card per
approved task, put in "Cần làm" with its linked assignees as card members. People move the cards themselves.
- HttpTrelloClient talks to api.trello.com with the team bot's key and token. Only task titles, names, deadlines,
  quotes and the meeting title are sent, never audio (D06).
- FakeTrelloClient sends nothing. Its cards are marked so the export is labelled "fake" (D07) and can be done for real
  later.
Boards and cards carry an ID line in their description, so a board or card created just before a crash is found again
instead of being created twice. Errors are TrelloError with a short message for the host; the key and the token never
appear in one."""
from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

from ..settings import Settings

log = logging.getLogger("meetingone.trello")
API = "https://api.trello.com/1"
TIMEOUT_S = 20
MIN_INTERVAL_S = 0.11     # Trello allows about 100 requests per 10 seconds per token
MAX_TRIES = 4             # the first call + 3 retries
MAX_WAIT_S = 60           # a longer Retry-After is reported instead of blocking the export thread
TEXT_LIMIT = 16384        # characters of a card name or description
LISTS = ("Cần làm", "Đang làm", "Xong")  # the columns of the old in-app board; new cards go to the first
CARD_MARK = "MeetingOne ID: "
BOARD_MARK = "MeetingOne project: "
FAKE_PREFIX = "fake-"
USERNAME = re.compile(r"[a-z0-9_]{3,100}")  # what Trello allows in a username (use fullmatch)
_CARD_ID = re.compile(r"^" + re.escape(CARD_MARK) + r"(\S+/\S+)\s*$", re.MULTILINE)
_BOARD_ID = re.compile(r"^" + re.escape(BOARD_MARK) + r"(\S+)\s*$", re.MULTILINE)
_LINK_CHARS = re.compile(r"([\\\[\]<>])")  # enough to stop [text](url) and <url> links; the rest stays readable


class TrelloError(Exception):
    """`stop`: the same error would hit every other task (wrong key, no network...), so do not go on.
    `status`: Trello's HTTP status, when the error is an answer from Trello."""

    def __init__(self, message: str, stop: bool = False, status: int | None = None):
        super().__init__(message[:300])
        self.stop, self.status = stop, status


@dataclass(frozen=True)
class Card:
    card_id: str
    url: str | None


@dataclass(frozen=True)
class Board:
    board_id: str
    url: str | None
    todo_list_id: str


@dataclass(frozen=True)
class Member:
    member_id: str
    username: str


class TrelloClient(Protocol):
    fake: bool

    def find_member(self, username: str) -> Member | None:
        """The Trello account with this username; None when there is none."""

    def open_board(self, key: str, name: str) -> Board:
        """The project's board (found by its ID line "<install id>/<project id>", else created private in the
        workspace) with its lists."""

    def board_members(self, board_id: str) -> set[str]:
        """The member ids on the board now, however they got there."""

    def add_board_member(self, board_id: str, member_id: str) -> None: ...

    def remove_board_member(self, board_id: str, member_id: str) -> None: ...

    def existing_cards(self, board_id: str) -> dict[str, Card]:
        """Cards already on the board (archived ones too), by MeetingOne ID ("{meeting_id}/{task_id}")."""

    def create_card(self, list_id: str, fields: dict) -> Card: ...

    def add_card_member(self, card_id: str, member_id: str) -> None:
        """Put a board member on a card that already exists (someone who linked their account after the export)."""


class HttpTrelloClient:
    fake = False

    def __init__(self, api_key: str, token: str, workspace_id: str, session=None, sleep=time.sleep):
        self._key, self._token, self.workspace_id = api_key, token, workspace_id
        self._session, self._sleep = session, sleep
        self._last_call = 0.0
        self._lock = threading.Lock()  # the export thread and a profile request share the rate limit

    # ---- public ----
    def find_member(self, username: str) -> Member | None:
        try:
            data = self._call("GET", f"/members/{quote(username, safe='')}", params={"fields": "id,username"})
        except TrelloError as e:
            if e.status in (400, 404):
                return None
            raise
        if not data.get("id"):
            raise TrelloError("unexpected answer from Trello (no member id)")
        return Member(data["id"], data.get("username") or username)

    def open_board(self, key: str, name: str) -> Board:
        boards = self._call("GET", "/members/me/boards",
                            params={"filter": "all", "fields": "name,desc,closed,url,shortUrl,idOrganization"})
        mine = [b for b in boards if isinstance(b, dict) and board_key(b.get("desc")) == key
                and b.get("idOrganization") == self.workspace_id]
        if any(not b.get("closed") for b in mine):
            board = next(b for b in mine if not b.get("closed"))
        elif mine:
            raise TrelloError("the project's Trello board is closed: reopen it in Trello, then Retry", stop=True)
        else:
            board = self._call("POST", "/boards", {
                "name": name[:TEXT_LIMIT], "desc": board_description(key), "defaultLists": False,
                "idOrganization": self.workspace_id, "prefs_permissionLevel": "private"})
            if not isinstance(board, dict) or not board.get("id"):
                raise TrelloError("unexpected answer from Trello (no board id)", stop=True)
        return Board(board["id"], board.get("shortUrl") or board.get("url"), self._todo_list(board["id"]))

    def board_members(self, board_id: str) -> set[str]:
        members = self._call("GET", f"/boards/{_path(board_id)}/members", params={"fields": "id"})
        return {x["id"] for x in members if isinstance(x, dict) and x.get("id")} if isinstance(members, list) else set()

    def add_board_member(self, board_id: str, member_id: str) -> None:
        self._call("PUT", f"/boards/{_path(board_id)}/members/{_path(member_id)}", {"type": "normal"})

    def remove_board_member(self, board_id: str, member_id: str) -> None:
        try:
            self._call("DELETE", f"/boards/{_path(board_id)}/members/{_path(member_id)}")
        except TrelloError as e:
            if e.status not in (400, 404):  # not on the board any more: nothing to do
                raise

    def existing_cards(self, board_id: str) -> dict[str, Card]:
        cards = self._call("GET", f"/boards/{_path(board_id)}/cards/all", params={"fields": "desc,url,shortUrl"})
        found: dict[str, Card] = {}
        for c in cards if isinstance(cards, list) else []:
            key = card_key(c.get("desc"))
            if key and c.get("id"):
                found.setdefault(key, Card(c["id"], c.get("shortUrl") or c.get("url")))
        return found

    def create_card(self, list_id: str, fields: dict) -> Card:
        data = self._call("POST", "/cards", {"idList": list_id, "pos": "bottom", **fields})
        if not data.get("id"):
            raise TrelloError("unexpected answer from Trello (no card id)")
        return Card(data["id"], data.get("shortUrl") or data.get("url"))

    def add_card_member(self, card_id: str, member_id: str) -> None:
        self._call("POST", f"/cards/{_path(card_id)}/idMembers", {"value": member_id})

    # ---- internals ----
    def _todo_list(self, board_id: str) -> str:
        """The board's lists, created when missing (a stop right after the board was created leaves none)."""
        lists = self._call("GET", f"/boards/{_path(board_id)}/lists", params={"filter": "open", "fields": "name"})
        have = {x.get("name"): x.get("id") for x in lists if isinstance(x, dict)} if isinstance(lists, list) else {}
        for name in LISTS:
            if not have.get(name):
                made = self._call("POST", "/lists", {"name": name, "idBoard": board_id, "pos": "bottom"})
                if not made.get("id"):
                    raise TrelloError("unexpected answer from Trello (no list id)", stop=True)
                have[name] = made["id"]
        return have[LISTS[0]]

    def _call(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        """429 is retried as Trello asks. Other server errors and timeouts are retried only for reads: a card may have
        been created although the answer was lost, so the next export looks for it first."""
        if not self._key or not self._token or not self.workspace_id:
            raise TrelloError("TRELLO_API_KEY, TRELLO_TOKEN and TRELLO_WORKSPACE_ID must be set in .env", stop=True)
        if self._session is None:
            self._session = requests.Session()
        read_only = method == "GET"
        for n in range(1, MAX_TRIES + 1):
            last = n == MAX_TRIES
            self._throttle()
            try:  # key and token as query parameters, as Trello documents; never put the URL in a message
                r = self._session.request(method, API + path, json=body, timeout=TIMEOUT_S,
                                          params={**(params or {}), "key": self._key, "token": self._token},
                                          headers={"Accept": "application/json"},
                                          allow_redirects=False)  # a redirect would carry the key and token on
            except requests.Timeout:
                if read_only and not last:
                    self._sleep(2 ** n)
                    continue
                raise TrelloError(f"no answer from Trello within {TIMEOUT_S} s") from None
            except requests.RequestException as e:  # str(e) quotes the URL, which holds the token: type only
                raise TrelloError(f"cannot reach Trello ({type(e).__name__})", stop=True) from None
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    raise TrelloError("unexpected answer from Trello (not JSON)") from None
            limited = r.status_code == 429
            wait = self._retry_after(r, 2 ** n) if limited else 2 ** n
            if not last and wait <= MAX_WAIT_S and (limited or (read_only and r.status_code in (500, 502, 503, 504))):
                log.info("Trello HTTP %s, waiting %s s", r.status_code, wait)
                self._sleep(wait)
                continue
            # a bad key, a board the bot cannot see or a used-up limit fails every other task too
            raise TrelloError(self._problem(r), stop=r.status_code in (401, 403, 404, 429), status=r.status_code)
        raise AssertionError("unreachable")

    def _throttle(self) -> None:
        """Book the next free slot under the lock, then wait outside it: a long retry wait of the export thread never
        holds up a profile request."""
        with self._lock:
            slot = max(time.monotonic(), self._last_call + MIN_INTERVAL_S)
            self._last_call = slot
        wait = slot - time.monotonic()
        if wait > 0:
            self._sleep(wait)

    def _problem(self, r) -> str:
        """Trello answers errors in plain text ("invalid token") or JSON ({"message": ...})."""
        try:
            data = r.json()
            text = str(data.get("message") or data.get("error") or "") if isinstance(data, dict) else ""
        except ValueError:
            text = str(getattr(r, "text", "") or "")
        for secret in (self._token, self._key):
            if secret:
                text = text.replace(secret, "***")
        detail = " ".join(text.split())[:200]
        return f"Trello HTTP {r.status_code}" + (f": {detail}" if detail else "")

    @staticmethod
    def _retry_after(r, default: int) -> int:
        try:
            return max(1, int(r.headers.get("Retry-After", default)))
        except (TypeError, ValueError):
            return default


@dataclass
class FakeTrelloClient:
    """Sends nothing and remembers what it was asked to do (tests read it)."""
    fake: bool = True
    boards: dict[str, Board] = field(default_factory=dict)
    members: dict[str, set[str]] = field(default_factory=dict)  # board id -> member ids
    created: list[tuple[str, dict]] = field(default_factory=list)
    card_members: list[tuple[str, str]] = field(default_factory=list)

    def find_member(self, username: str) -> Member | None:
        return Member(FAKE_PREFIX + "member-" + username, username)

    def open_board(self, key: str, name: str) -> Board:
        if key not in self.boards:
            slug = re.sub(r"[^A-Za-z0-9]+", "-", key)
            bid = f"{FAKE_PREFIX}board-{slug}"
            self.boards[key] = Board(bid, f"https://trello.example/b/{bid}", f"{FAKE_PREFIX}list-{slug}")
        return self.boards[key]

    def board_members(self, board_id: str) -> set[str]:
        return set(self.members.get(board_id, set()))

    def add_board_member(self, board_id: str, member_id: str) -> None:
        self.members.setdefault(board_id, set()).add(member_id)

    def remove_board_member(self, board_id: str, member_id: str) -> None:
        self.members.setdefault(board_id, set()).discard(member_id)

    def existing_cards(self, board_id: str) -> dict[str, Card]:
        return {}

    def create_card(self, list_id: str, fields: dict) -> Card:
        self.created.append((list_id, fields))
        card_id = FAKE_PREFIX + re.sub(r"[^A-Za-z0-9]+", "-", card_key(fields["desc"]) or "card")
        return Card(card_id, f"https://trello.example/c/{card_id}")  # .example never resolves: clearly not a real card

    def add_card_member(self, card_id: str, member_id: str) -> None:
        self.card_members.append((card_id, member_id))


def make_client(settings: Settings) -> TrelloClient | None:
    """TRELLO_MODE: off -> None; fake / real force one; auto -> real when the key, token and workspace are all set."""
    mode = settings.trello_mode
    if mode == "off":
        return None
    keys = settings.trello_api_key and settings.trello_token and settings.trello_workspace_id
    if mode == "real" or (mode == "auto" and keys):
        return HttpTrelloClient(settings.trello_api_key, settings.trello_token, settings.trello_workspace_id)
    return FakeTrelloClient()


# ---- content (pure functions) ----
def _path(part: str) -> str:
    return quote(part, safe="")


def external_id(meeting_id: str, task_id: str) -> str:
    return f"{meeting_id}/{task_id}"


def card_key(desc: str | None) -> str | None:
    m = _CARD_ID.search(desc or "")
    return m.group(1) if m else None


def board_description(key: str) -> str:
    return ("Bảng công việc của dự án, tạo bởi MeetingOne. Mỗi thẻ là một việc đã được chủ trì xác nhận.\n\n"
            f"{BOARD_MARK}{key}")


def board_key(desc: str | None) -> str | None:
    m = _BOARD_ID.search(desc or "")
    return m.group(1) if m else None


def due_utc(deadline: str, timezone: str) -> str:
    """Local "YYYY-MM-DDTHH:MM" in the meeting's time zone -> the UTC time Trello stores."""
    try:
        local = dt.datetime.strptime(deadline, "%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo(timezone))
    except (ValueError, ZoneInfoNotFoundError):
        raise TrelloError(f"cannot read the deadline {deadline!r} in time zone {timezone!r}") from None
    return local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _line(text: str) -> str:
    return " ".join((text or "").split())


def _text(text: str) -> str:
    """One line of user text in the card description: no line breaks (so it cannot fake the ID line) and no link
    (a spoken "[x](http://...)" stays text)."""
    return _LINK_CHARS.sub(r"\\\1", _line(text))


def card_fields(*, meeting_id: str, task_id: str, title: str, assignees: list[str], member_ids: list[str],
                deadline: str | None, timezone: str, deadline_text: str | None, meeting: str,
                evidence: list[tuple[str, str]], base_url: str) -> dict:
    """The card of one task. Unknown values are left out or said to be unknown, never guessed (rule 6). The ID line
    is always last and always kept, so a card created before a crash is found again."""
    link = f"{base_url}/meetings/{quote(meeting_id)}?tab=tasks&task={quote(task_id)}"
    when = (deadline.replace("T", " ") + f" ({timezone})") if deadline else "chưa rõ"
    if deadline_text:
        when += f' — "{_text(deadline_text)}"'
    names = [_text(n) for n in assignees if _line(n)]
    head = (f"**Người phụ trách:** {', '.join(names) or 'chưa xác định'}\n"
            f"**Hạn:** {when}\n"
            f"**Cuộc họp:** {_text(meeting)}\n\n"
            "**Bằng chứng:**\n")
    tail = f"\n[Mở trong MeetingOne]({link})\n\n{CARD_MARK}{external_id(meeting_id, task_id)}"
    quotes = "".join(f'> {seg}: "{_text(q)}"\n' for seg, q in evidence)
    room = TEXT_LIMIT - len(head) - len(tail)
    if len(quotes) > room:
        quotes = quotes[:max(0, room - 2)] + "…\n"
    fields: dict = {"name": _line(title)[:TEXT_LIMIT] or task_id, "desc": head + quotes + tail}
    if deadline:
        fields["due"] = due_utc(deadline, timezone)
    if member_ids:
        fields["idMembers"] = ",".join(member_ids)
    return fields
