"""Transcript -> Gemini -> summary + task list (tasks.json, format 2.0.0).  Usage (from meetingone/):
  python -m ai.llm.run_extract --transcript PATH/x.transcript.json --out ai/llm/out/run1 [--meeting-date 2026-11-09]
Needs LLM_API_KEY (or GEMINI_API_KEY) in .env; model from LLM_MODEL (default gemini-3.8-flash)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import extract, gemini, prompt


def load_env(path: Path) -> None:
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def report_md(doc: dict, issues: list[dict], usage: dict, params: dict, seconds: float) -> str:
    L = ["# Task extraction report", "", "```json", json.dumps(params, indent=2, ensure_ascii=False), "```", "",
         f"- tasks: {len(doc['tasks'])}, time: {seconds:.1f} s",
         f"- tokens: prompt {usage.get('promptTokenCount')}, output {usage.get('candidatesTokenCount')}, "
         f"thinking {usage.get('thoughtsTokenCount')}", "", "## Tasks", "",
         "| id | assignee | deadline | deadline_text | title | evidence | conf |", "|---|---|---|---|---|---|---|"]
    for t in doc["tasks"]:
        a = t["assignee"]["display_name"] or "**unknown**"
        L.append(f"| {t['task_id']} | {a} | {t['deadline'] or ''} | {t['deadline_text'] or ''} | {t['title']} | "
                 f"{', '.join(e['segment_id'] for e in t['evidence'])} | {t['confidence'] if t['confidence'] is not None else ''} |")
    L += ["", f"## Issues fixed or rejected ({len(issues)})", ""]
    L += [f"- {json.dumps(i, ensure_ascii=False)}" for i in issues] or ["- none"]
    L += ["", "## Summary", "", doc.get("summary") or "(none)"]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--transcript", required=True)
    ap.add_argument("--out", required=True, help="output folder (git-ignored: contains real meeting content)")
    ap.add_argument("--meeting-date", default=None,
                    help="YYYY-MM-DD the meeting took place (default: the transcript's meeting_date). Relative dates "
                         "such as 'thứ Năm' or 'mai' are resolved from it")
    ap.add_argument("--model", default=None, help="default: LLM_MODEL from .env, else gemini-3.8-flash")
    ap.add_argument("--thinking", default=None,
                    help="Gemini 3 thinking level, e.g. low or high (default: the model's default, high). low = faster")
    ap.add_argument("--retries", type=int, default=6, help="attempts per model on 429/5xx/timeouts (default 6)")
    ap.add_argument("--fallback-model", action="append", default=[],
                    help="model to try if the main model still fails (overloaded); can be given several times. "
                         "Use exact ids from Google AI Studio")
    ap.add_argument("--timeout", type=int, default=300, help="seconds to wait for one Gemini answer")
    ap.add_argument("--reuse-raw", action="store_true", help="re-use the saved raw answer in --out (no API call)")
    a = ap.parse_args(argv)

    load_env(Path(".env"))
    key = os.environ.get("LLM_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    model = a.model or os.environ.get("LLM_MODEL") or "gemini-3.8-flash"
    tr = json.loads(Path(a.transcript).read_text(encoding="utf-8"))
    if a.meeting_date:
        tr["meeting_date"] = a.meeting_date
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    mid = tr["meeting_id"]
    raw_path = out / f"{mid}.llm_raw.json"
    t0 = time.time()
    user = prompt.build_user_prompt(tr)
    (out / f"{mid}.prompt.txt").write_text(prompt.SYSTEM + "\n\n=====\n\n" + user, encoding="utf-8")
    if a.reuse_raw and raw_path.exists():
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        answer = gemini.parse_answer(raw)
    else:
        if not key:
            sys.exit("LLM_API_KEY (or GEMINI_API_KEY) is not set; put it in .env, never in Git")
        models = [model] + a.fallback_model
        for k, m in enumerate(models):
            try:
                answer, raw = gemini.generate_json(prompt.SYSTEM, user, prompt.RESPONSE_SCHEMA, key, m,
                                                   timeout=a.timeout, thinking=a.thinking, retries=a.retries)
                model = m
                break
            except gemini.GeminiError as e:
                if k == len(models) - 1:
                    raise
                print(f"{m} failed: {str(e)[:200]}\n-> trying fallback model {models[k + 1]}", file=sys.stderr)
        raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    doc, issues = extract.build_tasks(answer, tr)
    extract.validate(doc, tr)  # fails loudly
    (out / f"{mid}.tasks.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    params = {"model": model, "thinking": a.thinking, "meeting_date": tr["meeting_date"], "transcript": str(a.transcript),
              "n_segments": len(tr["segments"])}
    (out / f"{mid}.extract_report.md").write_text(
        report_md(doc, issues, raw.get("usageMetadata") or {}, params, time.time() - t0), encoding="utf-8")
    dropped = sum(1 for i in issues if i["issue"] == "task_dropped")
    print(f"OK: {out / (mid + '.tasks.json')}  ({len(doc['tasks'])} tasks, {len(issues)} issues, {dropped} dropped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
