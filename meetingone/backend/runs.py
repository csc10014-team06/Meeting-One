"""Timing and cost of the AI steps, from the pipeline_runs table (demo order D07: "cost and timing from pipeline_runs").

    python -m backend.runs                 all meetings, newest first
    python -m backend.runs mtg_abc123      one meeting
    python -m backend.runs --json          machine-readable

Speech rows carry the speech report (seconds per stage, audio sent to the ASR, estimated ASR cost when
DEEPINFRA_PRICE_PER_MIN is set); LLM rows carry the model, token usage and seconds."""
from __future__ import annotations

import argparse
import datetime as dt
import json

from sqlalchemy import select

from .db import models as m
from .db.session import Database, upgrade
from .settings import Settings


def _secs(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    f = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return round((f(b) - f(a)).total_seconds(), 1)


def summarize(db: Database, meeting_id: str | None = None) -> list[dict]:
    with db.session() as s:
        q = select(m.PipelineRun, m.Meeting).join(m.Meeting, m.Meeting.meeting_id == m.PipelineRun.meeting_id)
        if meeting_id:
            q = q.where(m.PipelineRun.meeting_id == meeting_id)
        rows = s.execute(q.order_by(m.Meeting.created_at.desc(), m.PipelineRun.run_id)).all()
        out = []
        for run, mt in rows:
            info = json.loads(run.info or "{}")
            usage = info.get("usage") or {}
            out.append({
                "meeting_id": mt.meeting_id, "title": mt.title, "is_demo": bool(mt.is_demo),
                "audio_s": round((mt.audio_duration_ms or 0) / 1000, 1), "step": run.step, "ok": bool(run.ok),
                "model": run.model, "seconds": _secs(run.started_at, run.finished_at),
                "asr_audio_sent_s": info.get("audio_sent_to_asr_s"), "asr_cost_usd": info.get("estimated_asr_cost_usd"),
                "llm_prompt_tokens": usage.get("promptTokenCount"), "llm_output_tokens": usage.get("candidatesTokenCount"),
                "error": (info.get("error") or {}).get("code"),
            })
        return out


def _table(rows: list[dict]) -> str:
    if not rows:
        return "no pipeline runs yet"
    head = ["meeting", "audio s", "step", "ok", "model", "seconds", "ASR sent s", "ASR $", "LLM tokens in/out", "error"]
    body = [[f"{r['meeting_id']}{' (demo)' if r['is_demo'] else ''}", r["audio_s"], r["step"], "yes" if r["ok"] else "NO",
             (r["model"] or "")[:34], r["seconds"], r["asr_audio_sent_s"], r["asr_cost_usd"],
             f"{r['llm_prompt_tokens']}/{r['llm_output_tokens']}" if r["llm_prompt_tokens"] is not None else None,
             r["error"]] for r in rows]
    cells = [[("" if v is None else str(v)) for v in row] for row in [head, *body]]
    w = [max(len(row[i]) for row in cells) for i in range(len(head))]
    return "\n".join("  ".join(c.ljust(w[i]) for i, c in enumerate(row)) for row in cells)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Timing and cost of the AI steps per meeting (pipeline_runs)")
    ap.add_argument("meeting_id", nargs="?")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    settings = Settings.from_env()
    upgrade(settings.db_url)
    rows = summarize(Database(settings.db_url), a.meeting_id)
    print(json.dumps(rows, ensure_ascii=False, indent=1) if a.json else _table(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
