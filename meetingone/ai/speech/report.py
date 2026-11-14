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


def build(doc, sim, members, cluster_ids, assignments, timings, sent_ms, price_per_min, overlap_notes, params) -> dict:
    names = {sp["speaker_id"]: sp["display_name"] for sp in doc["speakers"]}
    return {
        "params": params,
        "members": members,
        "clusters": [{"cluster": a.cluster, "speaker_id": cluster_ids.get(a.cluster),
                      "assigned_to": a.member, "similarity": a.similarity, "reason": a.reason,
                      "similarities": {m: round(float(sim[a.cluster, j]), 3) for j, m in enumerate(members)}}
                     for a in assignments],
        "talk_time_s": {f"{k} ({names.get(k)})": round(v / 1000, 1) for k, v in talk_time_ms(doc).items()},
        "timings_s": {k: round(v, 2) for k, v in timings.items()},
        "audio_sent_to_api_s": round(sent_ms / 1000, 1),
        "estimated_api_cost_usd": estimate_cost(sent_ms, price_per_min),
        "price_per_min_usd": price_per_min,
        "overlap_cases": overlap_notes,
        "n_segments": len(doc["segments"]),
    }


def to_markdown(r: dict) -> str:
    params = {k: v for k, v in r["params"].items() if k != "small_cluster_merges"}
    merges = r["params"].get("small_cluster_merges") or []
    L = ["# Speech pipeline test report", "", "## Parameters", "```json", json.dumps(params, indent=2, ensure_ascii=False), "```",
         "", f"## Cluster merges ({len(merges)})", "",
         *([f"- cluster {m['cluster']} ({m['windows']} windows) -> {m['into']} (sim {m['similarity']}, {m.get('why', 'too_small')})"
            for m in merges] or ["- none"]),
         "", "## Similarity (rows = diarized speakers, cols = members)", "",
         "| speaker | " + " | ".join(r["members"]) + " | assigned | sim | reason |",
         "|---|" + "---|" * (len(r["members"]) + 3)]
    for c in r["clusters"]:
        L.append(f"| {c['speaker_id']} | " + " | ".join(f"{c['similarities'][m]:.2f}" for m in r["members"]) +
                 f" | {c['assigned_to'] or 'unknown (null)'} | {'' if c['similarity'] is None else round(c['similarity'], 2)} | {c['reason']} |")
    L += ["", "## Talk time (s)", ""] + [f"- {k}: {v}" for k, v in r["talk_time_s"].items()]
    L += ["", "## Timings (s)", ""] + [f"- {k}: {v}" for k, v in r["timings_s"].items()]
    cost, ppm = r["estimated_api_cost_usd"], r["price_per_min_usd"]
    cost_txt = "not computed (pass --price-per-min or set DEEPINFRA_PRICE_PER_MIN)" if cost is None else f"${cost} at ${ppm}/min"
    L += ["", "## API", "", f"- audio sent: {r['audio_sent_to_api_s']} s (chunk overlaps counted)",
          f"- estimated cost: {cost_txt}",
          "", f"## Overlap cases ({len(r['overlap_cases'])})", ""]
    L += [f"- {o['segment_id']} [{o['start_ms']}-{o['end_ms']} ms]: winner {o['winner_share']:.0%} vs other {o['other_share']:.0%}"
          for o in r["overlap_cases"]] or ["- none"]
    return "\n".join(L) + "\n"
