"""Answer questions from one meeting, validate all citations, and rate-limit in memory."""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections import defaultdict, deque

from ai.ask.prompt import format_transcript
from ai.config import Config
from ai.llm.gemini import GeminiError

from ..settings import Settings

_WINDOW_S = 60.0
_requests: dict[int, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def check_rate_limit(user_id: int, maximum: int, now: float | None = None) -> bool:
    """Consume one slot if this user is below the rolling 60-second limit."""
    now = time.monotonic() if now is None else now
    with _lock:
        events = _requests[user_id]
        while events and now - events[0] >= _WINDOW_S:
            events.popleft()
        if len(events) >= maximum:
            return False
        events.append(now)
        return True


def clear_rate_limits() -> None:
    with _lock:
        _requests.clear()


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _fake_answer(question: str, segments: list, speakers: list) -> dict:
    """Deterministic local keyword matcher. It never calls the LLM."""
    stop = {"trong", "cuoc", "hop", "cua", "nhung", "nao", "gi", "the", "bao", "nhieu", "la", "ai", "co", "khong", "duoc", "voi", "cho", "ve", "mot", "hay", "giup", "minh", "ban", "anh", "chi"}
    words = {w for w in re.findall(r"[a-z0-9]+", _fold(question)) if len(w) >= 3 and w not in stop}
    if not words:
        return {"found": False, "answer": None, "citations": []}
    ranked = []
    for seg in segments:
        text_words = set(re.findall(r"[a-z0-9]+", _fold(seg.text)))
        score = len(words & text_words)
        if score:
            ranked.append((score, -seg.start_ms, seg))
    if not ranked:
        return {"found": False, "answer": None, "citations": []}
    seg = max(ranked, key=lambda row: (row[0], row[1]))[2]
    speaker = next((s for s in speakers if s.speaker_id == seg.speaker_id), None)
    return {"found": True, "answer": f"Trong cuộc họp có nhắc: {seg.text}", "citations": [
        {"segment_id": seg.segment_id, "quote": seg.text, "speaker_id": seg.speaker_id,
         "speaker_name": speaker.display_name if speaker else None,
         "start_ms": seg.start_ms, "end_ms": seg.end_ms}]}


def _real_answer(question: str, transcript: str, settings: Settings) -> dict:
    cfg = Config.from_env(settings.env_file)
    if not cfg.llm_api_key:
        raise GeminiError("LLM_API_KEY (or GEMINI_API_KEY) is not configured")
    from ai.ask.answer import answer

    # A person waits for this answer: short timeout and few retries (not the batch pipeline's 300 s x 6), and no
    # fallback model is tried once the time budget of one request is spent.
    models = [cfg.llm_model, *cfg.llm_fallback_models]
    deadline = time.monotonic() + settings.ask_timeout_s
    last_error = None
    for model in dict.fromkeys(models):
        if last_error is not None and time.monotonic() >= deadline:
            break
        try:
            return answer(question, transcript, cfg.llm_api_key, model, timeout=max(1, settings.ask_timeout_s),
                          retries=max(1, settings.ask_retries), thinking=cfg.llm_thinking)
        except GeminiError as exc:
            last_error = exc
    raise GeminiError(str(last_error or "Gemini request failed"))


def _words(text: str) -> list[str]:
    """Lower-case, accent-free word tokens ("Đồng ý" -> ["dong", "y"])."""
    return re.findall(r"[a-z0-9]+", _fold(text).replace("đ", "d"))


# Function words and the usual paraphrase words of an answer ("X là người phụ trách ..., hạn cuối là ngày ...").
# They carry no fact, so they are ignored when checking that an answer is backed by its cited lines.
_GLUE = set(
    "la cua va duoc da se co khong nguoi phu trach chiu nhiem viec han cuoi ngay thang luc vao trong cuoc hop nhac "
    "cho voi ve nay do vi nen thi ma cung con hay hoac mot cac nhung nhom ban minh toi ho ai gi nao dung sai chua "
    "hien dang rang theo tu den sang truoc sau phai can lam thuc nhan giao ra ngoai them nua chi chinh tat ca moi "
    "deu van roi xong hoan thanh du kien the nhu vay khi neu".split())
_LINE_PREFIX = re.compile(r"^\s*\[?seg_\d+\]?\s*(\(\d{1,3}:\d{2}\)\s*)?")


def _strip_line_prefix(quote: str, seg, speaker_names: dict) -> str:
    """Models often copy the whole prompt line ("[seg_0004] (00:38) Hân: Mình soạn ...") or wrap the quote in
    quotation marks. Drop exactly that decoration; the spoken words must still match the segment verbatim."""
    q = _LINE_PREFIX.sub("", quote).strip().strip('"“”').strip()
    for name in (speaker_names.get(seg.speaker_id), seg.speaker_id):
        if name and q.startswith(f"{name}:"):
            return q[len(name) + 1:].strip()
    return q


def answer_is_grounded(answer: str, cited_segments: list, speaker_names: dict) -> bool:
    """Server-side check that the answer says what its cited lines say, not only that the citations exist.

    A model talked into writing a poem, role-playing or doing sums can still attach one real quote; the citation then
    checks out but the answer is not from the meeting. Rules (on accent-free words of the cited lines plus their
    speakers' names), loose enough for a summary in the model's own words:
    - every number in the answer appears in them (no invented date);
    - no clause with three or more fact words shares none of them with the cited lines (a poem line, an added fact
      such as "email để M.Nhật lo sau", general knowledge);
    - over the whole answer, at least 40% of the fact words come from the cited lines."""
    evidence: set[str] = set()
    for seg in cited_segments:
        evidence.update(_words(seg.text))
        evidence.update(_words(speaker_names.get(seg.speaker_id) or ""))
    if any(w.isdigit() and w not in evidence for w in _words(answer)):
        return False
    total = backed = 0
    for clause in re.split(r"[.!?;:\n]+|,\s", answer):
        facts = [w for w in _words(clause) if w not in _GLUE]
        hits = sum(w in evidence for w in facts)
        if len(facts) >= 3 and hits == 0:
            return False
        total, backed = total + len(facts), backed + hits
    return total == 0 or backed * 5 >= total * 2


def validate_citations(result: dict, meeting_id: str, segments: list, speakers: list, min_quote_chars: int = 8) -> dict:
    """Trust no model-provided IDs or metadata. Retain exact quotes from this meeting only, and only an answer
    backed by the lines it cites (answer_is_grounded).

    A quote shorter than min_quote_chars (e.g. "." or "Vy") proves nothing and is dropped, unless it is the whole
    segment text (a short line such as "Đồng ý." is real evidence)."""
    if not isinstance(result, dict) or result.get("found") is not True:
        return {"found": False, "answer": None, "citations": []}
    by_id = {s.segment_id: s for s in segments if s.meeting_id == meeting_id}
    speaker_names = {s.speaker_id: s.display_name for s in speakers}
    citations = []
    seen = set()
    for raw in result.get("citations") or []:
        if not isinstance(raw, dict):
            continue
        seg = by_id.get(str(raw.get("segment_id", "")))
        quote = raw.get("quote")
        if not seg or not isinstance(quote, str):
            continue
        quote = quote.strip()
        if quote not in seg.text:
            quote = _strip_line_prefix(quote, seg, speaker_names)
        if not quote or quote not in seg.text or (seg.segment_id, quote) in seen:
            continue
        if len(quote) < min_quote_chars and quote != seg.text.strip():
            continue
        seen.add((seg.segment_id, quote))
        citations.append({"segment_id": seg.segment_id, "quote": quote,
                          "speaker_id": seg.speaker_id, "speaker_name": speaker_names.get(seg.speaker_id),
                          "start_ms": seg.start_ms, "end_ms": seg.end_ms})
    answer_text = result.get("answer")
    if not citations or not isinstance(answer_text, str) or not answer_text.strip():
        return {"found": False, "answer": None, "citations": []}
    if not answer_is_grounded(answer_text, [by_id[c["segment_id"]] for c in citations], speaker_names):
        return {"found": False, "answer": None, "citations": []}
    return {"found": True, "answer": answer_text.strip(), "citations": citations}


def answer_question(question: str, meeting_id: str, segments: list, speakers: list, settings: Settings) -> dict:
    if settings.pipeline == "fake":
        raw = _fake_answer(question, segments, speakers)
    else:
        raw = _real_answer(question, format_transcript(segments, speakers), settings)
    return validate_citations(raw, meeting_id, segments, speakers, settings.ask_min_quote_chars)
