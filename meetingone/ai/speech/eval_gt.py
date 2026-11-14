"""Compare a pipeline transcript with a ground-truth meeting script (no timestamps needed).

Usage (from meetingone/):
  python -m ai.speech.eval_gt --pred ai/speech/out/run3/meetingone_demo_004.transcript.json \
      --gt data/scripts/kichban3.ground_truth.tsv [--out ai/speech/out/run3/eval.md]

Ground truth format = the script sheet copied as text: rows `SEG_001 <tab> long_th <tab> "text..."` (text may span
several lines); `PART ...` rows are ignored. Words of both sides are normalised and aligned (difflib), so every GT word
that was recognised gets the predicted speaker. Reports:
  - WER (word error rate of the ASR text vs the script; the script is what people were told to say, so it is approximate)
  - speaker accuracy by name (labelling + diarization) and after the best 1:1 mapping (diarization only)
  - confusion matrix and per-turn results
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from scipy.optimize import linear_sum_assignment
import numpy as np

# usernames in the scripts -> display_name (CLAUDE.md roles)
USERNAMES = {"long_th": "Long", "nhat_npm": "N.Nhật", "truyen_lp": "Truyền", "nhat_dm": "M.Nhật",
             "han_htg": "Hân", "dieu_sp": "Diệu", "vy_th": "Vy"}
_ROW = re.compile(r"^(SEG_\d+)\s+([A-Za-z_.]+)\s*(.*)$")


def parse_gt(text: str) -> list[dict]:
    turns: list[dict] = []
    for line in text.splitlines():
        m = _ROW.match(line.strip())
        if m:
            turns.append({"seg": m.group(1), "speaker": USERNAMES.get(m.group(2), m.group(2)), "text": m.group(3)})
        elif line.strip().upper().startswith("PART "):
            continue
        elif turns:
            turns[-1]["text"] += "\n" + line
    for t in turns:
        t["text"] = t["text"].replace('"', " ").strip()
    if not turns:
        raise ValueError("no SEG_xxx rows found in the ground truth")
    return turns


# spoken vs written variants, so the WER is not inflated by spelling ("t" in the script is said "tui"/"tao"...)
_CANON = {"tui": "t", "tao": "t", "tớ": "t", "tôi": "t", "mày": "m", "hong": "không", "hông": "không", "ko": "không",
          "k": "không", "dzậy": "vậy", "zậy": "vậy", "ok": "ok", "oke": "ok", "okay": "ok"}
_NUM = {"0": "không", "1": "một", "2": "hai", "3": "ba", "4": "bốn", "5": "năm", "6": "sáu", "7": "bảy", "8": "tám",
        "9": "chín", "10": "mười", "11": "mười một", "12": "mười hai"}


def words(text: str) -> list[str]:
    t = unicodedata.normalize("NFC", text.lower())
    t = re.sub(r"=\)+|:\)+|\(+:|[^\w\s]", " ", t)  # drop emoticons and punctuation
    out: list[str] = []
    for w in t.split():
        w = _CANON.get(w, w)
        out.extend(_NUM[w].split() if w in _NUM else [w])
    return out


def evaluate(pred: dict, gt_turns: list[dict]) -> dict:
    names = {s["speaker_id"]: s["display_name"] for s in pred["speakers"]}
    pw, pspk = [], []
    for s in pred["segments"]:
        for w in words(s["text"]):
            pw.append(w)
            pspk.append(s["speaker_id"])
    gw, gspk, gturn = [], [], []
    for i, t in enumerate(gt_turns):
        for w in words(t["text"]):
            gw.append(w)
            gspk.append(t["speaker"])
            gturn.append(i)
    sm = difflib.SequenceMatcher(None, gw, pw, autojunk=False)
    subs = dels = ins = 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "replace":
            subs += min(i2 - i1, j2 - j1)
            dels += max(0, (i2 - i1) - (j2 - j1))
            ins += max(0, (j2 - j1) - (i2 - i1))
        elif op == "delete":
            dels += i2 - i1
        elif op == "insert":
            ins += j2 - j1
    matched = [(i, j) for a, b, n in sm.get_matching_blocks() for i, j in zip(range(a, a + n), range(b, b + n))]

    conf: dict[str, Counter] = defaultdict(Counter)  # gt member -> predicted speaker_id counts
    per_turn: dict[int, Counter] = defaultdict(Counter)
    for i, j in matched:
        conf[gspk[i]][pspk[j]] += 1
        per_turn[gturn[i]][pspk[j]] += 1
    label = lambda sid: f"{sid} ({names.get(sid) or 'null'})"
    by_name = sum(c for g, cnt in conf.items() for sid, c in cnt.items() if names.get(sid) == g)

    # best 1:1 mapping speaker_id -> gt member (pure diarization quality, ignores the names)
    gts, sids = sorted(conf), sorted({s for cnt in conf.values() for s in cnt})
    mat = np.array([[conf[g][s] for s in sids] for g in gts]) if gts and sids else np.zeros((0, 0))
    r, c = linear_sum_assignment(-mat) if mat.size else ([], [])
    best_map = {sids[j]: gts[i] for i, j in zip(r, c)}
    by_best = int(mat[r, c].sum()) if mat.size else 0

    turns = []
    for i, t in enumerate(gt_turns):
        cnt = per_turn.get(i, Counter())
        top = cnt.most_common(1)[0][0] if cnt else None
        share = cnt[top] / sum(cnt.values()) if cnt else 0.0
        turns.append({"seg": t["seg"], "gt": t["speaker"], "pred": label(top) if top else "(not recognised)",
                      "pred_name": names.get(top) if top else None, "share": round(share, 2),
                      "ok": bool(top) and names.get(top) == t["speaker"], "n_words": len(words(t["text"]))})
    n = max(len(matched), 1)
    return {
        "gt_words": len(gw), "pred_words": len(pw), "matched_words": len(matched),
        "wer": round((subs + dels + ins) / max(len(gw), 1), 3), "subs": subs, "dels": dels, "ins": ins,
        "speaker_acc_by_name": round(by_name / n, 3),
        "speaker_acc_best_mapping": round(by_best / n, 3),
        "best_mapping": {label(s): g for s, g in best_map.items()},
        "turn_acc": round(sum(t["ok"] for t in turns) / len(turns), 3),
        "confusion": {g: {label(s): c for s, c in cnt.most_common()} for g, cnt in sorted(conf.items())},
        "gt_words_per_member": dict(Counter(gspk)),
        "turns": turns,
    }


def to_markdown(r: dict) -> str:
    L = ["# Transcript vs ground truth", "",
         f"- words: script {r['gt_words']}, transcript {r['pred_words']}, aligned {r['matched_words']}",
         f"- **WER ≈ {r['wer']:.1%}** (sub {r['subs']}, del {r['dels']}, ins {r['ins']}; vs the script, so approximate)",
         f"- **speaker accuracy by name: {r['speaker_acc_by_name']:.1%}** of aligned words (diarization + labelling)",
         f"- speaker accuracy with the best 1:1 mapping: {r['speaker_acc_best_mapping']:.1%} (diarization only, names ignored)",
         f"- turns whose majority speaker has the right name: {r['turn_acc']:.1%}", "",
         "## Best mapping (diarized speaker -> script member)", ""]
    L += [f"- {k} -> {v}" for k, v in r["best_mapping"].items()]
    L += ["", "## Confusion (script member -> predicted speaker: aligned words)", ""]
    for g, cnt in r["confusion"].items():
        L.append(f"- **{g}** ({r['gt_words_per_member'].get(g, 0)} words): " + ", ".join(f"{k}: {v}" for k, v in cnt.items()))
    L += ["", "## Turns", "", "| seg | script | predicted (majority) | share | ok |", "|---|---|---|---|---|"]
    L += [f"| {t['seg']} | {t['gt']} | {t['pred']} | {t['share']:.0%} | {'✅' if t['ok'] else '❌'} |" for t in r["turns"]]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pred", required=True)
    ap.add_argument("--gt", required=True)
    ap.add_argument("--out", default=None, help="markdown output (default: next to --pred, <id>.eval.md)")
    a = ap.parse_args(argv)
    pred = json.loads(Path(a.pred).read_text(encoding="utf-8"))
    r = evaluate(pred, parse_gt(Path(a.gt).read_text(encoding="utf-8")))
    out = Path(a.out) if a.out else Path(a.pred).with_name(Path(a.pred).name.replace(".transcript.json", ".eval.md"))
    out.write_text(to_markdown(r), encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"WER {r['wer']:.1%} | speaker acc by name {r['speaker_acc_by_name']:.1%} | "
          f"best-mapping {r['speaker_acc_best_mapping']:.1%} | turns ok {r['turn_acc']:.1%}  -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
