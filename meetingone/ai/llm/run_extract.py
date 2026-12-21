"""Transcript -> Gemini -> summary + task list (tasks.json, format 2.0.0).  Usage (from meetingone/):
  python -m ai.llm.run_extract --transcript PATH/x.transcript.json --out ai/llm/out/run1 [--meeting-date 2026-11-09]
Needs LLM_API_KEY (or GEMINI_API_KEY) in .env; model from LLM_MODEL (default deepseek-ai/DeepSeek-V4.1-Flash-1017).
The work is done by ai.llm.pipeline.extract_tasks (also used by ai.pipeline for the backend)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..config import Config, load_env  # noqa: F401  (load_env re-exported for older commands)
from ..errors import PipelineError
from .pipeline import extract_tasks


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
    ap.add_argument("--model", default=None, help="default: LLM_MODEL from .env, else deepseek-ai/DeepSeek-V4.1-Flash-1017")
    ap.add_argument("--thinking", default=None,
                    help="Gemini 3 thinking level, e.g. low or high (default: the model's default, high). low = faster")
    ap.add_argument("--retries", type=int, default=6, help="attempts per model on 429/5xx/timeouts (default 6)")
    ap.add_argument("--fallback-model", action="append", default=[],
                    help="model to try if the main model still fails (overloaded); can be given several times. "
                         "Use exact ids from Google AI Studio")
    ap.add_argument("--timeout", type=int, default=300, help="seconds to wait for one Gemini answer")
    ap.add_argument("--reuse-raw", action="store_true", help="re-use the saved raw answer in --out (no API call)")
    a = ap.parse_args(argv)

    cfg = Config.from_env(".env")
    tr = json.loads(Path(a.transcript).read_text(encoding="utf-8"))
    out = Path(a.out)
    mid = tr["meeting_id"]
    try:
        doc, info = extract_tasks(tr, api_key=cfg.llm_api_key, key_for=cfg.llm_key_for, model=a.model or cfg.llm_model,
                                  fallback_models=a.fallback_model or cfg.llm_fallback_models,
                                  meeting_date=a.meeting_date, thinking=a.thinking or cfg.llm_thinking,
                                  timeout=a.timeout, retries=a.retries, workdir=out, reuse_raw=a.reuse_raw)
    except PipelineError as e:
        sys.exit(f"FAILED {e}" + (f"\n{json.dumps(e.details, ensure_ascii=False, indent=1)}" if e.details else ""))
    (out / f"{mid}.tasks.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    params = {k: info[k] for k in ("model", "thinking", "meeting_date", "n_segments")} | {"transcript": str(a.transcript)}
    (out / f"{mid}.extract_report.md").write_text(
        report_md(doc, info["issues"], info["usage"], params, info["seconds"]), encoding="utf-8")
    dropped = sum(1 for i in info["issues"] if i["issue"] == "task_dropped")
    print(f"OK: {out / (mid + '.tasks.json')}  ({len(doc['tasks'])} tasks, {len(info['issues'])} issues, {dropped} dropped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
