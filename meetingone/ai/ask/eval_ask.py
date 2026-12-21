"""Local-only Ask evaluation on demo_001: python -m ai.ask.eval_ask (requires a real Gemini key).

Each model answer goes through the server's citation check (backend.services.ask.validate_citations) before it is
scored, so the numbers describe what a user sees, not the raw model output."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ai.ask.answer import answer
from ai.ask.prompt import format_transcript
from ai.config import Config
from backend.services.ask import validate_citations
from backend.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "data" / "samples" / "meetingone_demo_001.transcript.json"
CASES = [
    ("Cuộc họp thống nhất đầu vào và đầu ra của MeetingOne là gì?", {"seg_0001"}),
    ("Ai kiểm thử các API và trước ngày nào?", {"seg_0002"}),
    ("Vy nhận chuẩn bị những gì và hạn khi nào?", {"seg_0004"}),
    ("Ai làm giao diện demo tải file lên và xem transcript?", {"seg_0005"}),
    ("Long nhận việc gì về repo và API key?", {"seg_0007"}),
    ("Ngân sách cuối cùng được chốt là bao nhiêu?", set()),
    ("Cuộc họp diễn ra tại phòng nào?", set()),
    ("Ai sẽ gửi email cho khách hàng sau cuộc họp?", set()),
    ("File ghi âm sẽ được giữ trong bao lâu?", set()),
    ("Địa chỉ máy chủ triển khai production là gì?", set()),
]


def score(results: list[tuple[set[str], dict]]) -> dict[str, float | int]:
    cited = [(expected, c.get("segment_id")) for expected, result in results
             for c in result.get("citations", []) if c.get("segment_id")]
    correct = sum(sid in expected for expected, sid in cited)
    answerable = [(expected, result) for expected, result in results if expected]
    no_answer = [(expected, result) for expected, result in results if not expected]
    return {
        "citation_precision": correct / len(cited) if cited else 0.0,
        "citation_recall": sum(bool(expected.intersection(c.get("segment_id") for c in result.get("citations", [])))
                                for expected, result in answerable) / len(answerable) if answerable else 0.0,
        "not_found_accuracy": sum(result.get("found") is False for _, result in no_answer) / len(no_answer) if no_answer else 0.0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)
    cfg = Config.from_env(ROOT / ".env")
    model = args.model or cfg.llm_model
    key = cfg.llm_key_for(model)
    if not key:
        parser.error(f"no API key for {model}: set DEEPINFRA_API_KEY (DeepInfra models) or GEMINI_API_KEY / "
                     "LLM_API_KEY (gemini-*) in meetingone/.env before running the live evaluation")
    transcript = json.loads(SAMPLE.read_text(encoding="utf-8"))
    speakers = [type("Speaker", (), item)() for item in transcript["speakers"]]
    meeting_id = transcript["meeting_id"]
    segments = [type("Segment", (), {**item, "meeting_id": meeting_id})() for item in transcript["segments"]]
    min_quote = Settings.ask_min_quote_chars  # the server default
    formatted = format_transcript(segments, speakers)
    results = []
    for question, expected in CASES:
        raw = answer(question, formatted, key, model, timeout=cfg.llm_timeout,
                     retries=cfg.llm_retries, thinking=cfg.llm_thinking)
        result = validate_citations(raw, meeting_id, segments, speakers, min_quote)
        results.append((expected, result))
        print(json.dumps({"question": question, "expected": sorted(expected), "result": result,
                          "dropped_citations": len(raw.get("citations") or []) - len(result["citations"])},
                         ensure_ascii=False))
    print(json.dumps(score(results), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
