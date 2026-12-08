"""Meeting minutes (biên bản) as one Markdown document: header, summary, tasks with evidence, optional transcript.

Rules (CLAUDE.md): unknown assignee/deadline is shown as unknown, never guessed; `confidence` is not exported (it is
display-only); rejected tasks are left out; a meeting the host has not confirmed carries an "AI draft" banner (D02),
demo/simulated content a demo banner (D07). Text from users and the LLM is untrusted: it is escaped so it cannot add
Markdown structure (headings, table cells, links) or raw HTML.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections.abc import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SECTIONS = ("summary", "tasks", "transcript")
DEFAULT_SECTIONS = ("summary", "tasks")
LANGS = ("vi", "en")

LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "title": "Biên bản họp", "untitled": "Cuộc họp không tên",
        "draft_banner": "⚠️ BẢN NHÁP AI – chủ trì chưa xác nhận, nội dung có thể còn thay đổi.",
        "demo_banner": "🧪 Dữ liệu xử lý sẵn / giả lập (demo), không phải nội dung thật của bản ghi âm.",
        "date": "Ngày họp", "duration": "Thời lượng", "host": "Chủ trì", "participants": "Người tham gia", "guests": "Khách mời",
        "project": "Dự án", "status": "Trạng thái", "exported": "Xuất lúc",
        "confirmed": "Chủ trì {host} đã xác nhận lúc {at}", "in_review": "Bản nháp AI, chủ trì đang duyệt",
        "summary": "Biên bản", "no_summary": "Chưa có biên bản.",
        "tasks": "Danh sách việc", "no_tasks": "Chưa có việc nào.",
        "col_task": "Việc", "col_assignee": "Người phụ trách", "col_deadline": "Hạn", "col_status": "Trạng thái",
        "draft": "Bản nháp", "approved": "Đã duyệt",
        "unknown_person": "Chưa xác định người phụ trách", "unknown_speaker": "Chưa xác định người nói",
        "evidence": "Bằng chứng", "no_evidence": "(không có bằng chứng)",
        "transcript": "Bản ghi", "no_transcript": "Chưa có bản ghi.",
        "by": "bởi",
    },
    "en": {
        "title": "Meeting minutes", "untitled": "Untitled meeting",
        "draft_banner": "⚠️ AI DRAFT – not confirmed by the host; the content may still change.",
        "demo_banner": "🧪 Pre-processed / simulated demo data, not the real content of the recording.",
        "date": "Date", "duration": "Duration", "host": "Host", "participants": "Participants", "guests": "Guests",
        "project": "Project", "status": "Status", "exported": "Exported",
        "confirmed": "Confirmed by host {host} on {at}", "in_review": "AI draft, the host is reviewing it",
        "summary": "Summary", "no_summary": "No summary yet.",
        "tasks": "Tasks", "no_tasks": "No tasks.",
        "col_task": "Task", "col_assignee": "Assignee", "col_deadline": "Deadline", "col_status": "Status",
        "draft": "Draft", "approved": "Approved",
        "unknown_person": "Assignee not identified", "unknown_speaker": "Speaker not identified",
        "evidence": "Evidence", "no_evidence": "(no evidence)",
        "transcript": "Transcript", "no_transcript": "No transcript yet.",
        "by": "by",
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


def ident(value: str | None) -> str:
    """An id (seg_0042, spk_01): only id characters are kept, so it needs no escaping and stays readable."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "", value or "")


def paragraphs(text: str | None) -> list[str]:
    """Multi-line untrusted text -> escaped paragraphs (blank lines separate paragraphs, single newlines are kept)."""
    out = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = [inline(x) for x in block.splitlines() if x.strip()]
        if lines:
            out.append("  \n".join(lines))  # two trailing spaces = hard line break
    return out


def quote_text(text: str | None) -> str:
    """A verbatim quote shown inside “…”: escaped like inline text."""
    return inline(text)


# --- formatting -----------------------------------------------------------------------------------------------------
def clock(ms: int | None) -> str:
    s = max(0, int(ms or 0)) // 1000
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _zone(name: str | None) -> dt.tzinfo:
    try:
        return ZoneInfo(name or "Asia/Ho_Chi_Minh")
    except (ZoneInfoNotFoundError, ValueError):
        return dt.timezone.utc


def local_time(iso_utc: str | None, tz: str | None) -> str | None:
    """'2026-11-21T02:12:00.000Z' -> '2026-11-21 09:12' in the meeting's time zone."""
    if not iso_utc:
        return None
    t = dt.datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(_zone(tz)).strftime("%Y-%m-%d %H:%M")


def deadline(value: str | None, text: str | None) -> str:
    """D10: 'YYYY-MM-DDTHH:MM' -> 'YYYY-MM-DD HH:MM'. Unknown -> '—' plus the words that were said, never a guess."""
    if value:
        shown = value.replace("T", " ")
        return f"{shown} ({inline(text)})" if text and text.strip() else shown
    return f"— (“{inline(text)}”)" if text and text.strip() else "—"


def slug(title: str | None, meeting_id: str) -> str:
    """ASCII file name stem: no path characters, no quotes (safe in Content-Disposition)."""
    s = unicodedata.normalize("NFKD", (title or "").replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].strip("-")
    mid = re.sub(r"[^A-Za-z0-9_-]+", "", meeting_id)[:40]
    return "-".join(x for x in ("bien-ban", s, mid) if x)


# --- document -------------------------------------------------------------------------------------------------------
def render_meeting_markdown(meeting, *, speakers: Iterable, segments: Iterable, tasks: Iterable[dict],
                            include: Iterable[str], lang: str, exported_by: str | None, simulated: bool,
                            now: str) -> str:
    """meeting: models.Meeting; speakers/segments: models.Speaker/Segment; tasks: serialize.task dicts.
    `now` is an ISO UTC time (models.now_iso()), passed in so the output is deterministic in tests."""
    L = LABELS[lang]
    inc = set(include)
    tz = meeting.timezone
    names = {sp.speaker_id: sp.display_name for sp in speakers}

    def speaker_name(speaker_id: str | None) -> str:
        if speaker_id and names.get(speaker_id):
            return inline(names[speaker_id])
        return f"{L['unknown_speaker']} ({ident(speaker_id)})" if speaker_id else L["unknown_speaker"]

    out: list[str] = [f"# {L['title']}: {inline(meeting.title) or L['untitled']}", ""]
    confirmed = meeting.review_state == "confirmed"
    if not confirmed:
        out += [f"> {L['draft_banner']}", ""]
    if simulated:
        out += [f"> {L['demo_banner']}", ""]

    host = meeting.host.display_name if meeting.host else None
    parts = sorted(meeting.participants, key=lambda p: (p.role != "host", p.user.display_name.lower()))
    status = (L["confirmed"].format(host=inline(host) or "—", at=local_time(meeting.confirmed_at, tz) or "—")
              if confirmed else L["in_review"])
    rows = [(L["date"], f"{inline(meeting.meeting_date)} ({inline(tz)})")]
    if meeting.audio_duration_ms:
        rows.append((L["duration"], clock(meeting.audio_duration_ms)))
    rows += [(L["host"], inline(host) or "—"),
             (L["participants"], ", ".join(inline(p.user.display_name) for p in parts) or "—")]
    if meeting.guests:  # D16: people without an account, added by name
        rows.append((L["guests"], ", ".join(inline(g.display_name) for g in meeting.guests)))
    if meeting.project:
        rows.append((L["project"], inline(meeting.project.name)))
    rows += [(L["status"], status),
             (L["exported"], f"{local_time(now, tz)}" + (f" {L['by']} {inline(exported_by)}" if exported_by else ""))]
    out += ["| | |", "|---|---|", *[f"| {k} | {v} |" for k, v in rows], ""]

    n = 0
    if "summary" in inc:
        n += 1
        out += [f"## {n}. {L['summary']}", ""]
        paras = paragraphs(meeting.summary)
        out += [x for p in paras for x in (p, "")] if paras else [f"*{L['no_summary']}*", ""]

    seg_by_id = {g.segment_id: g for g in segments}
    if "tasks" in inc:
        n += 1
        kept = [t for t in tasks if t["status"] != "rejected"]
        out += [f"## {n}. {L['tasks']} ({len(kept)})", ""]
        if not kept:
            out += [f"*{L['no_tasks']}*", ""]
        else:
            out += [f"| # | {L['col_task']} | {L['col_assignee']} | {L['col_deadline']} | {L['col_status']} |",
                    "|---|---|---|---|---|"]
            for i, t in enumerate(kept, 1):
                # D17: every assignee, not only the first; an unresolved or empty name is shown as unknown
                people = [inline(x["display_name"]) or f"*{L['unknown_person']}*" for x in t.get("assignees") or []]
                who = ", ".join(people) or inline(t["assignee"]["display_name"]) or f"*{L['unknown_person']}*"
                out.append(f"| {i} | {inline(t['title'])} | {who} | {deadline(t['deadline'], t.get('deadline_text'))}"
                           f" | {L.get(t['status'], inline(t['status']))} |")
            out += ["", f"### {L['evidence']}", ""]
            for i, t in enumerate(kept, 1):
                out += [f"**{i}. {inline(t['title'])}**", ""]
                if not t["evidence"]:
                    out.append(f"- {L['no_evidence']}")
                for e in t["evidence"]:
                    g = seg_by_id.get(e["segment_id"])
                    where = (f"{clock(g.start_ms)} · {ident(e['segment_id'])} · {speaker_name(g.speaker_id)}"
                             if g else ident(e["segment_id"]))
                    out.append(f"- \\[{where}\\] “{quote_text(e['quote'])}”")
                out.append("")

    if "transcript" in inc:
        n += 1
        segs = list(seg_by_id.values())
        out += [f"## {n}. {L['transcript']}", ""]
        if not segs:
            out += [f"*{L['no_transcript']}*", ""]
        for g in sorted(segs, key=lambda g: (g.start_ms, g.segment_id)):
            out += [f"**\\[{clock(g.start_ms)}\\] {speaker_name(g.speaker_id)}:** {inline(g.text)}", ""]

    return "\n".join(out).rstrip() + "\n"
