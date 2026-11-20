"""Prompt for summary + task extraction from a MeetingOne transcript (format 1.0.0)."""
from __future__ import annotations

import datetime

# Team roster (CLAUDE.md). Aliases help the model map how people are called in Vietnamese meetings.
ROSTER = {
    "Long": [],
    "N.Nhật": ["Nhật Nguyễn", "nhat_npm"],
    "Truyền": [],
    "M.Nhật": ["Nhật Đặng", "nhat_dm"],
    "Hân": [],
    "Diệu": [],
    "Vy": [],
}


def roster(participants: list[dict] | None = None) -> dict[str, list[str]]:
    """display_name -> aliases. participants (from the backend: [{display_name, aliases, sample_paths}]) replace the
    hard-coded team; None keeps ROSTER (CLI, tests)."""
    if participants is None:
        return ROSTER
    out: dict[str, list[str]] = {}
    for p in participants:
        name = (p.get("display_name") or "").strip()
        if name:
            out[name] = [a.strip() for a in (p.get("aliases") or []) if a and a.strip() and a.strip() != name]
    return out


_WEEKDAYS =["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]

SYSTEM = """You extract the meeting minutes and the task list from a Vietnamese team meeting transcript.
The output is only a DRAFT: a human reviews and approves every task. Be precise, never invent.

TASKS. A task is work that a person agreed to do or was given and accepted. Rules:
1. Only real commitments. An open suggestion that nobody accepted ("hay giao Hân làm không?") is NOT a task.
   A negative sentence ("không giao Long...", "chưa cần...") is NOT a task for that person.
2. If the owner, scope or deadline changes later in the meeting, use the FINAL decision (one task, not two).
   A recap at the end ("đọc lại công việc") confirms tasks; do not create duplicates from it.
3. assignee_name: exactly one name from the TEAM list, or null if unclear. "t/tui/tao/mình" = the speaker of that
   segment; "m/mày/bạn" = the person being addressed. Use the "also called" names of the TEAM list. If a name
   could mean more than one TEAM member (e.g. two people called Nhật: "Nhật Nguyễn" = N.Nhật, "Nhật Đặng" =
   M.Nhật, "Nhật" alone is ambiguous), use null. Never guess.
4. Deadline: deadline_date = YYYY-MM-DD, resolved from the meeting date (e.g. "ngày 10 tháng 11", "thứ Năm",
   "hôm nay", "mai"). deadline_time = HH:MM in 24 h ONLY if a time of day was said ("9 giờ tối" = 21:00,
   "6 giờ chiều" = 18:00, "4 giờ chiều" = 16:00, "10 giờ sáng" = 10:00, "trưa" = 12:00); otherwise null.
   If no day is known, both null. deadline_text = the original words about the deadline (or null).
5. evidence: 1-3 items. segment_id must be an id from the transcript. quote must be copied EXACTLY, character
   for character, from that segment's text (a contiguous part of it, not paraphrased, not translated).
   Prefer the segment where the task is assigned/accepted and the one with the deadline.
6. title: short Vietnamese description of the work (what, for whom), max ~20 words.
7. confidence: your confidence 0..1 that this is a real, correctly assigned task (display only).

SUMMARY: Vietnamese meeting minutes (biên bản), 5-10 sentences: purpose, decisions, who does what by when,
open points. Use the names, not speaker ids. Do not add facts that are not in the transcript."""

# Gemini responseSchema (OpenAPI subset)
RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "tasks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING"},
                    "assignee_name": {"type": "STRING", "nullable": True},
                    "deadline_date": {"type": "STRING", "nullable": True},
                    "deadline_time": {"type": "STRING", "nullable": True},
                    "deadline_text": {"type": "STRING", "nullable": True},
                    "evidence": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
                        "segment_id": {"type": "STRING"}, "quote": {"type": "STRING"}},
                        "required": ["segment_id", "quote"]}},
                    "confidence": {"type": "NUMBER", "nullable": True},
                },
                "required": ["title", "assignee_name", "deadline_date", "deadline_time", "deadline_text", "evidence",
                             "confidence"],
                "propertyOrdering": ["title", "assignee_name", "deadline_date", "deadline_time", "deadline_text",
                                     "evidence", "confidence"],
            },
        },
    },
    "required": ["summary", "tasks"],
    "propertyOrdering": ["summary", "tasks"],
}


def _mmss(ms: int) -> str:
    s = ms // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


def build_user_prompt(transcript: dict, meeting_date: str | None = None,
                      participants: list[dict] | None = None) -> str:
    date = meeting_date or transcript["meeting_date"]
    wd = _WEEKDAYS[datetime.date.fromisoformat(date).weekday()]
    names = {s["speaker_id"]: s["display_name"] for s in transcript["speakers"]}
    team = "\n".join(f"- {n}" + (f" (also called: {', '.join(a)})" if a else "")
                     for n, a in roster(participants).items())
    spk = "\n".join(f"- {sid}: {n or 'unknown speaker'}" for sid, n in names.items())
    lines = "\n".join(f"{s['segment_id']} | {_mmss(s['start_ms'])} | {names.get(s['speaker_id']) or s['speaker_id']}: {s['text']}"
                      for s in transcript["segments"])
    return (f"Meeting date: {date} ({wd}). Time zone: {transcript.get('timezone', 'Asia/Ho_Chi_Minh')}.\n\n"
            f"TEAM:\n{team}\n\nSPEAKERS in this transcript:\n{spk}\n\n"
            f"TRANSCRIPT (segment_id | mm:ss | speaker: text):\n{lines}\n")
