"""Compare an extracted tasks.json with an expected task list (TSV). Usage (from meetingone/):
  python -m ai.llm.eval_tasks --pred ai/llm/out/run1/<id>.tasks.json --gt data/scripts/kichban3.tasks_ground_truth.tsv

GT TSV columns: id, assignee (display name), deadline (YYYY-MM-DDTHH:MM or empty), required (yes/no), evidence
(script SEG ids, informative), title. Lines starting with # are comments.
Matching: expected and extracted tasks are paired 1:1 (Hungarian) on title word overlap + same assignee.
A pair counts if the assignee is the same and titles share >= 25 % of words, or titles share >= 50 %.
Reports: recall of required tasks, assignee / deadline (exact and same day) accuracy on found tasks, and extracted
tasks that match nothing (possibly invented)."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

_STOP = {"và", "cho", "các", "của", "với", "là", "có", "một", "những", "phần", "lại", "về", "để", "trong", "khi", "nha"}


def words(text: str) -> set[str]:
    t = unicodedata.normalize("NFC", (text or "").lower())
    return {w for w in re.sub(r"[^\w\s]", " ", t).split() if w not in _STOP}


def title_sim(gt: str, pred: str) -> float:
    a, b = words(gt), words(pred)
    return len(a & b) / max(1, min(len(a), len(b)))


def parse_gt(text: str) -> list[dict]:
    rows = [l for l in text.splitlines() if l.strip() and not l.startswith("#")]
    head = [h.strip() for h in rows[0].split("\t")]
    out = []
    for l in rows[1:]:
        r = dict(zip(head, [c.strip() for c in l.split("\t")]))
        out.append({"id": r["id"], "assignee": r["assignee"] or None, "deadline": r.get("deadline") or None,
                    "required": r.get("required", "yes").lower().startswith("y"), "title": r["title"]})
    return out


def evaluate(pred: dict, gt: list[dict]) -> dict:
    P = pred["tasks"]
    if P and gt:
        sim = np.array([[title_sim(g["title"], p["title"]) for p in P] for g in gt])
        same = np.array([[g["assignee"] == p["assignee"]["display_name"] for p in P] for g in gt], dtype=float)
        rows, cols = linear_sum_assignment(-(sim + same))
        pairs = [(i, j) for i, j in zip(rows, cols) if (same[i, j] and sim[i, j] >= 0.25) or sim[i, j] >= 0.5]
    else:
        sim, pairs = None, []
    matched = {i: j for i, j in pairs}
    used = set(matched.values())
    rows_out = []
    for i, g in enumerate(gt):
        j = matched.get(i)
        p = P[j] if j is not None else None
        rows_out.append({
            "gt": g["id"], "required": g["required"], "gt_assignee": g["assignee"], "gt_deadline": g["deadline"],
            "pred": p["task_id"] if p else None,
            "pred_assignee": p["assignee"]["display_name"] if p else None,
            "pred_deadline": p["deadline"] if p else None,
            "assignee_ok": bool(p) and p["assignee"]["display_name"] == g["assignee"],
            "deadline_ok": bool(p) and p["deadline"] == g["deadline"],
            "day_ok": bool(p) and (p["deadline"] or "")[:10] == (g["deadline"] or "")[:10],
            "title_sim": round(float(sim[i, j]), 2) if p else None, "gt_title": g["title"],
            "pred_title": p["title"] if p else None})
    req = [r for r in rows_out if r["required"]]
    found = [r for r in req if r["pred"]]
    extra = [p for j, p in enumerate(P) if j not in used]
    n = max(1, len(found))
    return {
        "n_pred": len(P), "n_required": len(req), "required_found": len(found),
        "recall_required": round(len(found) / max(1, len(req)), 3),
        "assignee_acc": round(sum(r["assignee_ok"] for r in found) / n, 3),
        "deadline_exact_acc": round(sum(r["deadline_ok"] for r in found) / n, 3),
        "deadline_day_acc": round(sum(r["day_ok"] for r in found) / n, 3),
        "optional_found": sum(1 for r in rows_out if not r["required"] and r["pred"]),
        "unmatched_pred": [{"task_id": p["task_id"], "assignee": p["assignee"]["display_name"], "deadline": p["deadline"],
                            "title": p["title"]} for p in extra],
        "rows": rows_out,
    }


def to_markdown(r: dict) -> str:
    L = ["# Tasks vs expected", "",
         f"- **required tasks found: {r['required_found']}/{r['n_required']}** ({r['recall_required']:.0%})",
         f"- on found required tasks: assignee {r['assignee_acc']:.0%}, deadline exact (day + time) "
         f"{r['deadline_exact_acc']:.0%}, same day {r['deadline_day_acc']:.0%}",
         f"- optional tasks also extracted: {r['optional_found']}",
         f"- extracted tasks matching nothing (check: invented or missing from the expected list): {len(r['unmatched_pred'])}",
         "", "| expected | req | assignee (exp → got) | deadline (exp → got) | match | title sim |", "|---|---|---|---|---|---|"]
    for x in r["rows"]:
        ok = "✅" if x["pred"] and x["assignee_ok"] and x["deadline_ok"] else ("⚠️" if x["pred"] else ("❌" if x["required"] else "–"))
        L.append(f"| {x['gt']} {x['gt_title'][:50]} | {'yes' if x['required'] else 'no'} | {x['gt_assignee']} → "
                 f"{x['pred_assignee'] or ''} | {x['gt_deadline'] or '-'} → {x['pred_deadline'] or '-'} | "
                 f"{ok} {x['pred'] or 'not found'} | {x['title_sim'] if x['title_sim'] is not None else ''} |")
    L += ["", "## Extracted tasks that match nothing", ""]
    L += [f"- {u['task_id']} {u['assignee']} {u['deadline'] or '-'}: {u['title']}" for u in r["unmatched_pred"]] or ["- none"]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pred", required=True)
    ap.add_argument("--gt", required=True)
    a = ap.parse_args(argv)
    r = evaluate(json.loads(Path(a.pred).read_text(encoding="utf-8")), parse_gt(Path(a.gt).read_text(encoding="utf-8")))
    out = Path(a.pred).with_name(Path(a.pred).name.replace(".tasks.json", ".tasks_eval.md"))
    out.write_text(to_markdown(r), encoding="utf-8")
    print(f"required found {r['required_found']}/{r['n_required']} | assignee {r['assignee_acc']:.0%} | "
          f"deadline exact {r['deadline_exact_acc']:.0%} (same day {r['deadline_day_acc']:.0%}) | "
          f"unmatched extracted {len(r['unmatched_pred'])}  -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
