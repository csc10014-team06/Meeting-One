"""Print a raw DeepInfra response in its ORIGINAL order, to check whether timestamps follow the text.
Usage: python -m ai.speech.inspect_raw ai/speech/out/run3/meetingone_demo_004.raw.chunk00.json [N]"""
import json
import sys


def main() -> None:
    path, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 25
    r = json.load(open(path, encoding="utf-8"))
    print("keys:", sorted(r))
    for key in ("segments", "speaker_segments", "words"):
        items = r.get(key) or []
        if not isinstance(items, list):
            continue
        starts = [x.get("start") for x in items if isinstance(x, dict) and isinstance(x.get("start"), (int, float))]
        back = sum(1 for a, b in zip(starts, starts[1:]) if b < a)
        print(f"\n== {key}: {len(items)} items, start goes BACKWARDS {back} times"
              f"{'' if not starts else f', first start {starts[0]}, max start {max(starts)}'}")
        if items:
            print("   fields:", sorted(items[0]) if isinstance(items[0], dict) else type(items[0]).__name__)
        for x in items[:n if key != "words" else 10]:
            if isinstance(x, dict):
                print(f"   {x.get('start')!s:>8} - {x.get('end')!s:<8} {str(x.get('speaker', '')):<11} {str(x.get('text', x.get('word', '')))[:70]}")
    print("\ntext (first 300 chars):", (r.get("text") or "")[:300])


if __name__ == "__main__":
    main()
