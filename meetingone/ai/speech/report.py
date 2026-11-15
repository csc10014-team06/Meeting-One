"""Small test report: similarity matrix, assignment, talk time per speaker, timings, estimated API cost."""
from __future__ import annotations

import json
from collections import defaultdict


def talk_time_ms(doc: dict) -> dict[str, int]:
    t: dict[str, int] = defaultdict(int)
    for s in doc["segments"]:
        t[s["speaker_id"]] += s["end_ms"] - s["start_ms"]
    return dict(t)


def estimate_cost(sent_ms: int, price_per_min: float | None) -> float | None:
    return None if price_per_min is None else round(sent_ms / 60000 * price_per_min, 4)


def build(doc, sim, members, labels, label_ids, assignments, timings, sent_ms, price_per_min, params) -> dict:
    """labels: diarization labels in the row order of `sim`; label_ids: label -> speaker_id.
    sim is None when no voice samples were given (no naming)."""
    names = {sp["speaker_id"]: sp["display_name"] for sp in doc["speakers"]}
    return {
        "params": params,
        "members": members,
        "speakers": [{"label": labels[a.cluster], "speaker_id": label_ids.get(labels[a.cluster]),
                      "assigned_to": a.member, "similarity": a.similarity, "reason": a.reason,
                      "similarities": {m: round(float(sim[a.cluster, j]), 3) for j, m in enumerate(members)}}
                     for a in assignments] if sim is not None else
                    [{"label": l, "speaker_id": label_ids.get(l), "assigned_to": None, "similarity": None,
                      "reason": "no_voice_samples", "similarities": {}} for l in labels],
        "talk_time_s": {f"{k} ({names.get(k)})": round(v / 1000, 1) for k, v in talk_time_ms(doc).items()},
        "timings_s": {k: round(v, 2) for k, v in timings.items()},
        "audio_sent_to_asr_s": round(sent_ms / 1000, 1),
        "estimated_asr_cost_usd": estimate_cost(sent_ms, price_per_min),
        "price_per_min_usd": price_per_min,
        "n_segments": len(doc["segments"]),
    }


def to_markdown(r: dict) -> str:
    L = ["# Speech pipeline test report", "", "## Parameters", "```json",
         json.dumps(r["params"], indent=2, ensure_ascii=False), "```",
         "", "## Similarity (rows = diarized speakers, cols = members)", "",
         "| speaker | label | " + " | ".join(r["members"]) + " | assigned | sim | reason |",
         "|---|---|" + "---|" * (len(r["members"]) + 3)]
    for c in r["speakers"]:
        sim = "" if c["similarity"] is None else round(c["similarity"], 2)
        L.append(f"| {c['speaker_id']} | {c['label']} | " + " | ".join(f"{c['similarities'][m]:.2f}" for m in r["members"])
                 + f" | {c['assigned_to'] or 'unknown (null)'} | {sim} | {c['reason']} |")
    L += ["", "## Talk time (s)", ""] + [f"- {k}: {v}" for k, v in r["talk_time_s"].items()]
    L += ["", "## Timings (s)", ""] + [f"- {k}: {v}" for k, v in r["timings_s"].items()]
    cost, ppm = r["estimated_asr_cost_usd"], r["price_per_min_usd"]
    cost_txt = "not computed (pass --price-per-min or set DEEPINFRA_PRICE_PER_MIN)" if cost is None else f"${cost} at ${ppm}/min"
    L += ["", "## API", "", f"- audio sent to ASR: {r['audio_sent_to_asr_s']} s (turn clips incl. padding)",
          f"- estimated ASR cost: {cost_txt} (+ diarization, billed separately)"]
    return "\n".join(L) + "\n"
