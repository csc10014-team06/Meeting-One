"""Notion client for the one-way task export (D20 plan 2): find the pages of a meeting, create a page for a task.

- HttpNotionClient talks to api.notion.com. Only task titles, names, deadlines, quotes and the meeting title are sent,
  never audio (D06).
- FakeNotionClient sends nothing. Its pages are marked so the export is labelled "fake" (D07) and can be done for real
  later.
Errors are NotionError with a short message for the host. The token never appears in one."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import quote

from ..settings import Settings

log = logging.getLogger("meetingone.notion")
API = "https://api.notion.com/v1"
TIMEOUT_S = 20
MIN_INTERVAL_S = 0.35     # Notion allows about 3 requests per second per connection
MAX_TRIES = 4             # the first call + 3 retries
MAX_WAIT_S = 60           # a longer Retry-After is reported instead of blocking the export thread
TEXT_LIMIT = 2000         # characters in one rich_text item
LIST_LIMIT = 100          # items in one rich_text array, blocks in one request
NAME_LIMIT = 100          # characters of a select / multi_select option
ID_PROPERTY = "MeetingOne ID"
FAKE_PREFIX = "fake-"


class NotionError(Exception):
    """`stop`: the same error would hit every other task (wrong token, no network...), so do not go on."""

    def __init__(self, message: str, stop: bool = False):
        super().__init__(message[:300])
        self.stop = stop


@dataclass(frozen=True)
class Page:
    page_id: str
    url: str | None


class NotionClient(Protocol):
    fake: bool

    def existing_pages(self, meeting_id: str) -> dict[str, Page]:
        """Pages already in Notion for this meeting, by MeetingOne ID ("{meeting_id}/{task_id}")."""

    def create_page(self, properties: dict, children: list[dict]) -> Page: ...


class HttpNotionClient:
    fake = False

    def __init__(self, token: str, database_id: str, version: str, session=None, sleep=time.sleep):
        self._token, self.database_id, self.version = token, database_id, version
        self._session, self._sleep = session, sleep
        self._source_id: str | None = None
        self._last_call = 0.0

    # ---- public ----
    def existing_pages(self, meeting_id: str) -> dict[str, Page]:
        found: dict[str, Page] = {}
        body: dict = {"filter": {"property": ID_PROPERTY, "rich_text": {"starts_with": f"{meeting_id}/"}},
                      "page_size": 100}
        # from 2026-12-01 on, a query returns only the title unless the properties are asked for
        params = {"filter_properties": ID_PROPERTY} if self.version >= "2026-12-01" else None
        while True:
            data = self._call("POST", f"/data_sources/{self._data_source()}/query", body, params, read_only=True)
            for p in data.get("results") or []:
                prop = (p.get("properties") or {}).get(ID_PROPERTY)
                if prop is None:  # without it we would create every page a second time
                    raise NotionError(f'Notion did not return the "{ID_PROPERTY}" property', stop=True)
                key = "".join(x.get("plain_text") or "" for x in prop.get("rich_text") or [])
                found.setdefault(key, Page(p["id"], p.get("url")))
            if not data.get("has_more") or not data.get("next_cursor"):
                return found
            body["start_cursor"] = data["next_cursor"]

    def create_page(self, properties: dict, children: list[dict]) -> Page:
        data = self._call("POST", "/pages", {
            "parent": {"type": "data_source_id", "data_source_id": self._data_source()},
            "properties": properties, "children": children})
        if not data.get("id"):
            raise NotionError("unexpected answer from Notion (no page id)")
        return Page(data["id"], data.get("url"))

    # ---- internals ----
    def _data_source(self) -> str:
        """Since version 2025-09-03 rows live in a data source of the database. Ours must have exactly one."""
        if self._source_id is None:
            data = self._call("GET", f"/databases/{quote(self.database_id, safe='')}", read_only=True)
            sources = data.get("data_sources")
            if sources is None:
                raise NotionError("NOTION_VERSION must be 2025-09-03 or newer", stop=True)
            if len(sources) != 1:
                raise NotionError(f"the Notion database must have exactly one data source, found {len(sources)}",
                                  stop=True)
            self._source_id = sources[0]["id"]
        return self._source_id

    def _call(self, method: str, path: str, body: dict | None = None, params: dict | None = None, *,
              read_only: bool = False) -> dict:
        """429 / 529 are retried as Notion asks. Other server errors and timeouts are retried only for reads: a page may
        have been created although the answer was lost, so the next export looks for it first."""
        import requests

        if not self._token or not self.database_id:
            raise NotionError("NOTION_TOKEN and NOTION_DATABASE_ID must be set in .env", stop=True)
        if self._session is None:
            self._session = requests.Session()
        for n in range(1, MAX_TRIES + 1):
            last = n == MAX_TRIES
            self._throttle()
            try:
                r = self._session.request(method, API + path, json=body, params=params, timeout=TIMEOUT_S, headers={
                    "Authorization": f"Bearer {self._token}", "Notion-Version": self.version})
            except requests.Timeout:
                if read_only and not last:
                    self._sleep(2 ** n)
                    continue
                raise NotionError(f"no answer from Notion within {TIMEOUT_S} s") from None
            except requests.RequestException as e:  # str(e) may quote the Authorization header: name the type only
                raise NotionError(f"cannot reach Notion ({type(e).__name__})", stop=True) from None
            if r.status_code == 200:
                try:
                    return r.json()
                except ValueError:
                    raise NotionError("unexpected answer from Notion (not JSON)") from None
            code, message = self._problem(r)
            limited = r.status_code in (429, 529) and code != "public_api_request_blocked"
            wait = self._retry_after(r, 2 ** n) if limited else 2 ** n
            if not last and wait <= MAX_WAIT_S and (limited or (read_only and r.status_code in (500, 502, 503, 504))):
                log.info("Notion HTTP %s, waiting %s s", r.status_code, wait)
                self._sleep(wait)
                continue
            # a bad token, a database that is not shared or a used-up limit fails every other task too
            raise NotionError(message, stop=limited or r.status_code in (401, 403, 404, 429))
        raise AssertionError("unreachable")

    def _throttle(self) -> None:
        wait = self._last_call + MIN_INTERVAL_S - time.monotonic()
        if wait > 0:
            self._sleep(wait)
        self._last_call = time.monotonic()

    def _problem(self, r) -> tuple[str, str]:
        try:
            data = r.json()
        except ValueError:
            data = {}
        data = data if isinstance(data, dict) else {}
        code = str(data.get("code") or "")
        detail = " ".join(str(data.get("message") or "").replace(self._token, "***").split())[:200]
        return code, f"Notion HTTP {r.status_code}" + (f" {code}" if code else "") + (f": {detail}" if detail else "")

    @staticmethod
    def _retry_after(r, default: int) -> int:
        try:
            return max(1, int(r.headers.get("Retry-After", default)))
        except ValueError:
            return default


@dataclass
class FakeNotionClient:
    """Sends nothing and remembers the pages it was asked to create (tests read them)."""
    fake: bool = True
    created: list[tuple[dict, list[dict]]] = field(default_factory=list)

    def existing_pages(self, meeting_id: str) -> dict[str, Page]:
        return {}

    def create_page(self, properties: dict, children: list[dict]) -> Page:
        self.created.append((properties, children))
        key = properties[ID_PROPERTY]["rich_text"][0]["text"]["content"]
        page_id = FAKE_PREFIX + re.sub(r"[^A-Za-z0-9]+", "-", key)
        return Page(page_id, f"https://notion.example/{page_id}")  # .example never resolves: clearly not a real page


def make_client(settings: Settings) -> NotionClient | None:
    """NOTION_MODE: off -> None; fake / real force one; auto -> real when the token and the database id are both set."""
    mode = settings.notion_mode
    if mode == "off":
        return None
    if mode == "real" or (mode == "auto" and settings.notion_token and settings.notion_database_id):
        return HttpNotionClient(settings.notion_token, settings.notion_database_id, settings.notion_version)
    return FakeNotionClient()


# ---- page content (pure functions) ----
def _rich(text: str) -> list[dict]:
    return [{"type": "text", "text": {"content": text[i:i + TEXT_LIMIT]}} for i in range(0, len(text), TEXT_LIMIT)]


def _option(name: str, taken: set[str] | None = None) -> str:
    """A select option: no commas (Notion refuses them), at most NAME_LIMIT characters. With `taken`, two people with
    the same name stay two options ("An", "An (2)"); Notion compares option names without case."""
    base = " ".join(name.replace(",", " ").split())[:NAME_LIMIT]
    out, n = base, 1
    while taken is not None and out.casefold() in taken:
        n += 1
        suffix = f" ({n})"
        out = base[:NAME_LIMIT - len(suffix)] + suffix
    if taken is not None:
        taken.add(out.casefold())
    return out


def external_id(meeting_id: str, task_id: str) -> str:
    return f"{meeting_id}/{task_id}"


def page_properties(*, meeting_id: str, task_id: str, title: str, assignees: list[str], deadline: str | None,
                    timezone: str, deadline_text: str | None, meeting: str, project: str | None,
                    evidence: list[tuple[str, str]], confidence: float | None, base_url: str) -> dict:
    """The properties of docs/notion-setup.md. Unknown values are left out, never guessed (rule 6). Status is not sent:
    Notion owns it."""
    taken: set[str] = set()
    names = [_option(n, taken) for n in assignees if n and n.strip(" ,")]
    props: dict = {
        "Name": {"title": _rich(title[:TEXT_LIMIT])},
        "Assignees": {"multi_select": [{"name": n} for n in names[:LIST_LIMIT]]},
        "Meeting": {"rich_text": _rich(meeting[:TEXT_LIMIT])},
        "Evidence": {"rich_text": _rich("\n".join(f'{seg}: "{q}"' for seg, q in evidence))[:LIST_LIMIT]},
        "MeetingOne link": {"url": f"{base_url}/meetings/{quote(meeting_id)}?tab=tasks&task={quote(task_id)}"},
        ID_PROPERTY: {"rich_text": _rich(external_id(meeting_id, task_id))},
    }
    if deadline:  # local time + time zone: Notion wants no UTC offset in `start` then
        props["Deadline"] = {"date": {"start": f"{deadline}:00", "time_zone": timezone}}
    if deadline_text:
        props["Deadline text"] = {"rich_text": _rich(deadline_text[:TEXT_LIMIT])}
    if project and project.strip(" ,"):
        props["Project"] = {"select": {"name": _option(project)}}
    if confidence is not None:  # shown only, never used for a decision (rule 2)
        props["Confidence"] = {"number": confidence}
    return props


def page_children(evidence: list[tuple[str, str]]) -> list[dict]:
    """One quote block per evidence, so the page can be read without opening the app."""
    return [{"object": "block", "type": "quote", "quote": {"rich_text": _rich(f"{seg}: {q}")[:LIST_LIMIT]}}
            for seg, q in evidence[:LIST_LIMIT]]
