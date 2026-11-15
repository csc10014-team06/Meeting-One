"""Turn the model's answer into a valid tasks.json (format 2.0.0). Nothing from the model is trusted:
names, segment ids, quotes and dates are all checked; every repair or rejection is reported."""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

from .prompt import ROSTER

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "tasks.schema.json"
DEFAULT_TIME = "23:59"  # decision D10: a day without a time of day -> 23:59


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def fix_quote(quote: str, text: str) -> tuple[str | None, str]:
    """-> (exact quote or None, status). Exact substring: ok. Same words with different spacing/case: repaired to the
    exact slice of the segment text. Otherwise: not found."""
    q = _ws(quote or "").strip(" \"'“”")
    if not q:
        return None, "empty"
    if q in text:
        return q, "ok"
    pattern = r"\s+".join(re.escape(w) for w in q.split(" "))
    m = re.search(pattern, text, flags=re.IGNORECASE)
    if m:
        return m.group(0), "repaired"
    return None, "not_in_segment"


def canonical_name(name: str | None, roster: dict[str, list[str]] | None = None) -> str | None:
    """Model's name -> one display_name of the team, or None. A name that fits several people is ambiguous: None
    (never guess, e.g. "Nhật" when N.Nhật and M.Nhật both take part)."""
    if not name:
        return None
    n = _ws(name).lower()
    hits = [canon for canon, aliases in (ROSTER if roster is None else roster).items()
            if n in [canon.lower()] + [a.lower() for a in aliases]]
    return hits[0] if len(hits) == 1 else None


def deadline_value(date: str | None, time: str | None) -> tuple[str | None, str]:
    """-> (YYYY-MM-DDTHH:MM or None, status)."""
    if not date:
        return None, "none"
    try:
        d = datetime.date.fromisoformat(date.strip())
    except ValueError:
        return None, "bad_date"
    if time:
        m = re.fullmatch(r"\s*(\d{1,2})[:hH](\d{2})?\s*", time)
        if m and int(m.group(1)) < 24 and int(m.group(2) or 0) < 60:
            return f"{d.isoformat()}T{int(m.group(1)):02d}:{int(m.group(2) or 0):02d}", "time_said"
        return f"{d.isoformat()}T{DEFAULT_TIME}", "bad_time_defaulted"
    return f"{d.isoformat()}T{DEFAULT_TIME}", "time_defaulted"


def build_tasks(answer: dict, transcript: dict, *, source: str = "transcript",
                roster: dict[str, list[str]] | None = None) -> tuple[dict, list[dict]]:
    """-> (tasks document, issues). Tasks without any valid evidence are dropped (evidence is mandatory)."""
    seg_text = {s["segment_id"]: s["text"] for s in transcript["segments"]}
    by_name = {}
    for s in transcript["speakers"]:
        if s["display_name"]:
            by_name.setdefault(s["display_name"], s["speaker_id"])
    issues: list[dict] = []
    tasks = []
    for i, t in enumerate(answer.get("tasks") or [], 1):
        title = _ws(t.get("title") or "")
        where = {"model_task": i, "title": title}
        evidence = []
        for ev in t.get("evidence") or []:
            sid = (ev.get("segment_id") or "").strip()
            if sid not in seg_text:
                issues.append({**where, "issue": "unknown_segment_id", "segment_id": sid})
                continue
            q, status = fix_quote(ev.get("quote") or "", seg_text[sid])
            if status == "repaired":
                issues.append({**where, "issue": "quote_repaired", "segment_id": sid})
            if q is None:
                issues.append({**where, "issue": f"quote_{status}", "segment_id": sid, "quote": ev.get("quote")})
                continue
            if all(e["segment_id"] != sid or e["quote"] != q for e in evidence):
                evidence.append({"segment_id": sid, "quote": q})
        if not title or not evidence:
            issues.append({**where, "issue": "task_dropped", "reason": "no title" if not title else "no valid evidence"})
            continue
        raw_name = t.get("assignee_name")
        name = canonical_name(raw_name, roster)
        if raw_name and not name:
            issues.append({**where, "issue": "assignee_not_in_team", "assignee_name": raw_name})
        deadline, dstatus = deadline_value(t.get("deadline_date"), t.get("deadline_time"))
        if dstatus in ("bad_date", "bad_time_defaulted"):
            issues.append({**where, "issue": dstatus, "deadline_date": t.get("deadline_date"),
                           "deadline_time": t.get("deadline_time")})
        conf = t.get("confidence")
        conf = None if not isinstance(conf, (int, float)) else min(1.0, max(0.0, float(conf)))
        tasks.append({
            "task_id": f"task_{len(tasks) + 1:04d}",
            "title": title,
            # speaker_id only if that person speaks in this transcript; display_name from the team list (P02 open)
            "assignee": {"speaker_id": by_name.get(name) if name else None, "display_name": name},
            "deadline": deadline,
            "deadline_text": _ws(t["deadline_text"]) if t.get("deadline_text") else None,
            "evidence": evidence,
            "confidence": conf,
        })
    doc = {"format_version": "2.0.0", "meeting_id": transcript["meeting_id"],
           "timezone": transcript.get("timezone", "Asia/Ho_Chi_Minh"), "source": source,
           "summary": _ws(answer.get("summary") or "") or None, "tasks": tasks}
    return doc, issues


def validate(doc: dict, transcript: dict, schema_path: Path = SCHEMA_PATH) -> None:
    """Fail loudly: schema + every evidence points to an existing segment and quotes it exactly."""
    import jsonschema

    jsonschema.validate(doc, json.loads(Path(schema_path).read_text(encoding="utf-8")))
    seg_text = {s["segment_id"]: s["text"] for s in transcript["segments"]}
    for t in doc["tasks"]:
        for ev in t["evidence"]:
            if ev["segment_id"] not in seg_text or ev["quote"] not in seg_text[ev["segment_id"]]:
                raise ValueError(f"{t['task_id']}: evidence {ev} is not an exact quote of an existing segment")
