"""Meeting minutes (biên bản) as one short Markdown document: title and date, the summary as bullet points, then the
tasks grouped by person, each with its deadline. Nothing else (no options, no transcript, no evidence, no status).

Rules (CLAUDE.md): unknown assignee/deadline is shown as unknown, never guessed; `confidence` is not exported (it is
display-only); rejected tasks are left out; a meeting the host has not confirmed carries an "AI draft" banner (D02),
demo/simulated content a demo banner (D07). Text from users and the LLM is untrusted: it is escaped so it cannot add
Markdown structure (headings, list items, links) or raw HTML.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

LANGS = ("vi", "en")

LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "title": "Biên bản họp", "untitled": "Cuộc họp không tên", "date": "Ngày họp",
        "draft_banner": "⚠️ BẢN NHÁP AI – chủ trì chưa xác nhận, nội dung có thể còn thay đổi.",
        "demo_banner": "🧪 Dữ liệu xử lý sẵn / giả lập (demo), không phải nội dung thật của bản ghi âm.",
        "summary": "Tóm tắt", "no_summary": "Chưa có tóm tắt.",
        "tasks": "Phân công công việc", "no_tasks": "Chưa có việc nào.",
        "unknown_person": "Chưa xác định người phụ trách",
        "due": "Hạn", "no_deadline": "Chưa có hạn", "said": "đã nói",
    },
    "en": {
        "title": "Meeting minutes", "untitled": "Untitled meeting", "date": "Date",
        "draft_banner": "⚠️ AI DRAFT – not confirmed by the host; the content may still change.",
        "demo_banner": "🧪 Pre-processed / simulated demo data, not the real content of the recording.",
        "summary": "Summary", "no_summary": "No summary yet.",
        "tasks": "Tasks by person", "no_tasks": "No tasks.",
        "unknown_person": "Assignee not identified",
        "due": "Due", "no_deadline": "No deadline", "said": "said",
    },
}

# --- escaping -------------------------------------------------------------------------------------------------------
_INLINE = re.compile(r"([\\`*\[\]<>|~])")
_UNDERSCORE = re.compile(r"(?<![^\W_])_|_(?![^\W_])")  # not between two letters/digits (segment_id stays readable)
_ENTITY = re.compile(r"&(?=#?\w+;)")
_LINE_START = re.compile(r"^(\s*)(?:([#>+=-])|(\d+)([.)]))")


def inline(text: str | None) -> str:
    """One line of untrusted text, safe inside a paragraph, a list item or a table cell."""
    s = " ".join((text or "").split())  # newlines and runs of spaces -> one space (no new block, no broken table row)
    s = _INLINE.sub(r"\\\1", s)
    s = _UNDERSCORE.sub(r"\\_", s)
    s = _ENTITY.sub(r"\\&", s)
    return _LINE_START.sub(_line_start, s)


def _line_start(mm: re.Match) -> str:
    """'# x' -> '\\# x'; '1. x' -> '1\\. x' (CommonMark escapes punctuation, not digits)."""
    if mm.group(2):
        return mm.group(1) + "\\" + mm.group(2)
    return mm.group(1) + mm.group(3) + "\\" + mm.group(4)


# --- formatting -----------------------------------------------------------------------------------------------------
def slug(title: str | None, meeting_id: str) -> str:
    """ASCII file name stem: no path characters, no quotes (safe in Content-Disposition)."""
    s = unicodedata.normalize("NFKD", (title or "").replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].strip("-")
    mid = re.sub(r"[^A-Za-z0-9_-]+", "", meeting_id)[:40]
    return "-".join(x for x in ("bien-ban", s, mid) if x)


# --- content --------------------------------------------------------------------------------------------------------
_BULLET = re.compile(r"^\s*(?:[-*•–]|\d+[.)])\s+")
_SENTENCE_END = re.compile(r"[.!?…]+[)\"”]?\s+")
# titles and place prefixes before a name ("TP. Hồ Chí Minh", "ThS. Lan") are not a sentence end
_ABBREV = re.compile(r"(?:^|\s)(?:TP|Tp|TS|ThS|PGS|GS|BS|KS|Mr|Mrs|Ms|Dr|Q|P)\.$")


def summary_points(text: str | None) -> list[str]:
    """The summary as bullet points (raw text, not escaped): one point per line, and a line of prose is split into its
    sentences (a sentence ends with . ! ? or … followed by a space and an upper-case letter, so "M.Nhật",
    "03/11/2026" or "TP. Hồ Chí Minh" are not cut). Bullet or number markers the summary already has are dropped."""
    points: list[str] = []
    for line in (text or "").splitlines():
        line = _BULLET.sub("", line).strip()
        start = 0
        for mm in _SENTENCE_END.finditer(line):
            if line[mm.end():mm.end() + 1].isupper() and not _ABBREV.search(line[start:mm.end()].rstrip()):
                points.append(line[start:mm.end()].strip())
                start = mm.end()
        points.append(line[start:].strip())
    return [p for p in points if p]


def _person_key(a: dict) -> tuple | None:
    """Who an assignee is: an account, a guest, else a named speaker; None when nobody is identified (never guessed)."""
    name = (a.get("display_name") or "").strip()
    if not name:
        return None
    if a.get("user_id") is not None:
        return ("user", a["user_id"])
    if a.get("guest_id") is not None:
        return ("guest", a["guest_id"])
    return ("name", name.casefold())


def tasks_by_person(tasks: Iterable[dict]) -> list[tuple[str | None, list[dict]]]:
    """Kept tasks grouped by person (D17: a task with several assignees is listed under each of them), people by name,
    the unidentified group last (name None). Inside a group: by deadline, tasks without one last, else meeting order."""
    groups: dict[tuple | None, tuple[str | None, list[dict]]] = {}
    for t in tasks:
        if t["status"] == "rejected":
            continue
        people = t.get("assignees") or [t.get("assignee") or {}]
        keys = {}
        for a in people:
            keys.setdefault(_person_key(a), (a.get("display_name") or "").strip() or None)
        for key, name in keys.items():
            groups.setdefault(key, (name, []))[1].append(t)
    order = sorted((k for k in groups if k is not None), key=lambda k: (groups[k][0] or "").casefold())
    if None in groups:
        order.append(None)
    return [(groups[k][0], sorted(groups[k][1], key=lambda t: (t["deadline"] is None, t["deadline"] or "")))
            for k in order]


def day(value: str | None, lang: str) -> str:
    """'2026-11-20' -> '20/11/2026' (vi) or unchanged (en)."""
    if not value:
        return "—"
    if lang == "vi" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value[:10]):
        y, mo, d = value[:10].split("-")
        return f"{d}/{mo}/{y}" + value[10:]
    return value


def due(t: dict, lang: str) -> str:
    """D10: 'YYYY-MM-DDTHH:MM' shown as a local date and time; 23:59 means only the day was said, so only the date is
    shown. Unknown -> 'no deadline' plus the words that were said, never a guessed date."""
    L = LABELS[lang]
    if t.get("deadline"):
        value = t["deadline"].removesuffix("T23:59").replace("T", " ")
        return f"{L['due']}: {day(value, lang)}"
    said = (t.get("deadline_text") or "").strip()
    return f"{L['no_deadline']} ({L['said']} “{inline(said)}”)" if said else L["no_deadline"]


# --- document -------------------------------------------------------------------------------------------------------
def render_meeting_markdown(meeting, *, tasks: Iterable[dict], lang: str, simulated: bool) -> str:
    """meeting: models.Meeting (title, meeting_date, summary, review_state); tasks: serialize.task dicts."""
    L = LABELS[lang]
    out: list[str] = [f"# {L['title']}: {inline(meeting.title) or L['untitled']}", "",
                      f"{L['date']}: {day(inline(meeting.meeting_date), lang)}", ""]
    if meeting.review_state != "confirmed":
        out += [f"> {L['draft_banner']}", ""]
    if simulated:
        out += [f"> {L['demo_banner']}", ""]

    out += [f"## {L['summary']}", ""]
    points = summary_points(meeting.summary)
    out += [f"- {inline(p)}" for p in points] if points else [f"*{L['no_summary']}*"]
    out.append("")

    out += [f"## {L['tasks']}", ""]
    groups = tasks_by_person(tasks)
    if not groups:
        out += [f"*{L['no_tasks']}*", ""]
    for name, items in groups:
        out += [f"### {inline(name) if name else L['unknown_person']} ({len(items)})", ""]
        out += [f"- {inline(t['title'])} — {due(t, lang)}" for t in items]
        out.append("")

    return "\n".join(out).rstrip() + "\n"
