"""Offline tests: no API key, no network. A fake Gemini answers on the agreed sample transcript."""
import os
import json
import sys
import types
from pathlib import Path

import jsonschema
import pytest

from ai.llm import eval_tasks, extract, gemini, prompt, run_extract

ROOT = Path(__file__).resolve().parents[3]
TRANSCRIPT = ROOT / "data" / "samples" / "meetingone_demo_001.transcript.json"
SCHEMA = json.loads((ROOT / "docs" / "schemas" / "tasks.schema.json").read_text(encoding="utf-8"))


def tr():
    return json.loads(TRANSCRIPT.read_text(encoding="utf-8"))


def seg(t, sid):
    return next(s["text"] for s in t["segments"] if s["segment_id"] == sid)


# ---- format 2.0.0 ----
def test_samples_follow_tasks_format_2():
    for f in sorted((ROOT / "data" / "samples").glob("meetingone_demo_00*.tasks.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        jsonschema.validate(d, SCHEMA)
        assert d["format_version"] == "2.0.0"
        assert all(t["deadline"] is None or t["deadline"].endswith("T23:59") for t in d["tasks"])


def test_schema_rejects_date_without_time():
    d = json.loads((ROOT / "data" / "samples" / "meetingone_demo_001.tasks.json").read_text(encoding="utf-8"))
    d["tasks"][0]["deadline"] = "2026-10-26"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(d, SCHEMA)
    d["tasks"][0]["deadline"] = "2026-10-26T24:00"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(d, SCHEMA)


# ---- helpers ----
def test_deadline_value_default_2359_and_said_time():
    assert extract.deadline_value("2026-11-10", "21:00") == ("2026-11-10T21:00", "time_said")
    assert extract.deadline_value("2026-11-10", "9h") == ("2026-11-10T09:00", "time_said")
    assert extract.deadline_value("2026-11-10", None) == ("2026-11-10T23:59", "time_defaulted")
    assert extract.deadline_value("2026-11-10", "tối") == ("2026-11-10T23:59", "bad_time_defaulted")
    assert extract.deadline_value(None, "21:00") == (None, "none")
    assert extract.deadline_value("10/11", None) == (None, "bad_date")


def test_fix_quote():
    text = "Mình sẽ kiểm thử trên ba file tiếng Việt và gửi bảng kết quả trước ngày 26/10."
    assert extract.fix_quote("gửi bảng kết quả trước ngày 26/10", text) == ("gửi bảng kết quả trước ngày 26/10", "ok")
    assert extract.fix_quote("  Gửi  bảng kết quả ", text) == ("gửi bảng kết quả", "repaired")
    assert extract.fix_quote("gửi báo cáo", text) == (None, "not_in_segment")
    assert extract.fix_quote("", text) == (None, "empty")


def test_canonical_name_and_nhat_rule():
    assert extract.canonical_name("Nhật Nguyễn") == "N.Nhật"
    assert extract.canonical_name("nhật đặng") == "M.Nhật"
    assert extract.canonical_name("Truyền") == "Truyền"
    assert extract.canonical_name("Nhật") is None  # ambiguous: never guess
    assert extract.canonical_name("Minh") is None


def test_prompt_has_date_weekday_aliases_and_segments():
    p = prompt.build_user_prompt(tr(), meeting_date="2026-11-09")
    assert "2026-11-09 (Thứ Hai)" in p and "Nhật Nguyễn" in p and "Nhật Đặng" in p
    assert "seg_0002 | 00:11 | N.Nhật:" in p


# ---- build + validate ----
def answer_for(t):
    return {"summary": "Họp chốt hướng làm MeetingOne.", "tasks": [
        {"title": "So sánh hai API speech-to-text", "assignee_name": "N.Nhật", "deadline_date": "2026-10-26",
         "deadline_time": None, "deadline_text": "trước ngày 26/10", "confidence": 0.9,
         "evidence": [{"segment_id": "seg_0002", "quote": "gửi bảng kết quả trước ngày 26/10"},
                      {"segment_id": "seg_0099", "quote": "x"}]},                       # unknown segment -> removed
        {"title": "Việc bịa", "assignee_name": "Long", "deadline_date": None, "deadline_time": None,
         "deadline_text": None, "confidence": 0.2,
         "evidence": [{"segment_id": "seg_0001", "quote": "câu không có trong đoạn này"}]},  # no valid evidence -> dropped
        {"title": "Việc của Nhật", "assignee_name": "Nhật", "deadline_date": "2026-10-25", "deadline_time": "21:00",
         "deadline_text": "9 giờ tối 25/10", "confidence": 1.7,
         "evidence": [{"segment_id": "seg_0001", "quote": seg(t, "seg_0001")[:20].upper()}]},  # case differs -> repaired
    ]}


def test_build_tasks_checks_everything():
    t = tr()
    doc, issues = extract.build_tasks(answer_for(t), t)
    extract.validate(doc, t)
    assert [x["task_id"] for x in doc["tasks"]] == ["task_0001", "task_0002"]
    a, b = doc["tasks"]
    assert a["assignee"] == {"speaker_id": "spk_02", "display_name": "N.Nhật"} and a["deadline"] == "2026-10-26T23:59"
    assert a["evidence"] == [{"segment_id": "seg_0002", "quote": "gửi bảng kết quả trước ngày 26/10"}]
    assert b["assignee"] == {"speaker_id": None, "display_name": None}  # bare "Nhật" is ambiguous
    assert b["deadline"] == "2026-10-25T21:00" and b["confidence"] == 1.0
    assert b["evidence"][0]["quote"] == seg(t, "seg_0001")[:20]  # repaired to the exact text
    kinds = [i["issue"] for i in issues]
    assert {"unknown_segment_id", "quote_not_in_segment", "task_dropped", "quote_repaired",
            "assignee_not_in_team"} <= set(kinds)
    assert doc["summary"] and doc["format_version"] == "2.0.0" and doc["timezone"] == "Asia/Ho_Chi_Minh"


def test_validate_fails_loudly_on_bad_evidence():
    t = tr()
    doc, _ = extract.build_tasks(answer_for(t), t)
    doc["tasks"][0]["evidence"][0]["quote"] = "paraphrased"
    with pytest.raises(ValueError, match="exact quote"):
        extract.validate(doc, t)


# ---- Gemini client ----
class R:
    def __init__(self, code, body):
        self.status_code, self._b, self.text = code, body, json.dumps(body)

    def json(self):
        return self._b


def ok_body(answer, finish="STOP"):
    return {"candidates": [{"finishReason": finish, "content": {"parts": [
        {"text": "thinking...", "thought": True}, {"text": json.dumps(answer, ensure_ascii=False)}]}}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}}


def test_generate_json_retries_429_with_retry_delay(monkeypatch):
    calls, sleeps = [], []
    rate = {"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]}}

    def post(url, headers, json, timeout):
        calls.append((url, headers, json))
        return R(429, rate) if len(calls) == 1 else R(200, ok_body({"summary": "s", "tasks": []}))

    exc = types.SimpleNamespace(Timeout=TimeoutError)
    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post, exceptions=exc))
    monkeypatch.setattr(gemini.time, "sleep", sleeps.append)
    ans, raw = gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "gemini-3.8-flash")
    assert ans == {"summary": "s", "tasks": []} and sleeps == [8.0]
    url, headers, body = calls[0]
    assert url.endswith("/models/gemini-3.8-flash:generateContent") and headers["x-goog-api-key"] == "KEY"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"] is prompt.RESPONSE_SCHEMA
    assert "temperature" not in body["generationConfig"]  # Gemini 3: keep the default temperature
    assert "thinkingConfig" not in body["generationConfig"]
    gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "gemini-3.8-flash", thinking="low")
    assert calls[-1][2]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}


def test_parse_answer_errors():
    with pytest.raises(gemini.GeminiError, match="MAX_TOKENS"):
        gemini.parse_answer(ok_body({"a": 1}, finish="MAX_TOKENS"))
    with pytest.raises(gemini.GeminiError, match="no candidates"):
        gemini.parse_answer({"promptFeedback": {"blockReason": "SAFETY"}})


# ---- CLI end to end ----
def test_run_extract_end_to_end_and_reuse(tmp_path, monkeypatch):
    t = tr()
    monkeypatch.setattr(gemini, "generate_json", lambda system, user, schema, key, model, timeout, thinking, retries: (answer_for(t), ok_body(answer_for(t))))
    monkeypatch.setenv("LLM_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    args = ["--transcript", str(TRANSCRIPT), "--out", str(out), "--meeting-date", "2026-10-24"]
    assert run_extract.main(args) == 0
    doc = json.loads((out / "meetingone_demo_001.tasks.json").read_text(encoding="utf-8"))
    jsonschema.validate(doc, SCHEMA)
    assert len(doc["tasks"]) == 2
    rep = (out / "meetingone_demo_001.extract_report.md").read_text(encoding="utf-8")
    assert "task_dropped" in rep and "N.Nhật" in rep
    assert "Meeting date: 2026-10-24" in (out / "meetingone_demo_001.prompt.txt").read_text(encoding="utf-8")
    monkeypatch.setattr(gemini, "generate_json", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.delenv("LLM_API_KEY")
    assert run_extract.main(args + ["--reuse-raw"]) == 0


# ---- evaluation ----
GT = """# comment
id\tassignee\tdeadline\trequired\tevidence\ttitle
T01\tN.Nhật\t2026-11-10T21:00\tyes\tSEG_009\tChọn hai đoạn ghi âm ngắn và gửi cả nhóm
T02\tDiệu\t2026-11-11T18:00\tyes\tSEG_014\tSửa thiết kế hướng dẫn tải âm thanh gửi cho Hân
T03\tVy\t2026-11-11T22:00\tyes\tSEG_030\tChuẩn bị bảng đối chiếu và câu hỏi
O01\tHân\t\tno\tSEG_052\tKiểm tra lại nút xác nhận
"""


def task(i, who, dl, title):
    return {"task_id": f"task_{i:04d}", "assignee": {"speaker_id": None, "display_name": who}, "deadline": dl,
            "title": title, "evidence": [], "deadline_text": None, "confidence": None}


def test_eval_tasks_metrics():
    gt = eval_tasks.parse_gt(GT)
    pred = {"tasks": [task(1, "N.Nhật", "2026-11-10T21:00", "Chọn hai đoạn ghi âm ngắn rõ ràng gửi nhóm"),
                      task(2, "Hân", "2026-11-11T18:00", "Sửa thiết kế hướng dẫn tải âm thanh gửi cho Hân"),  # wrong person
                      task(3, "Hân", None, "Kiểm tra lại nút xác nhận"),                                    # optional
                      task(4, "Long", None, "Đặt phòng họp")]}                                             # invented
    r = eval_tasks.evaluate(pred, gt)
    assert r["required_found"] == 2 and r["n_required"] == 3 and r["optional_found"] == 1
    assert r["assignee_acc"] == 0.5 and r["deadline_exact_acc"] == 1.0
    assert [u["task_id"] for u in r["unmatched_pred"]] == ["task_0004"]
    assert "not found" in eval_tasks.to_markdown(r)


def test_kichban3_ground_truth_parses():
    gt = eval_tasks.parse_gt((ROOT / "data" / "scripts" / "kichban3.tasks_ground_truth.tsv").read_text(encoding="utf-8"))
    req = [g for g in gt if g["required"]]
    assert len(req) == 7 and {g["assignee"] for g in req} == {"Long", "N.Nhật", "Diệu", "M.Nhật", "Truyền", "Vy", "Hân"}
    assert all(g["deadline"] and len(g["deadline"]) == 16 for g in req)


def test_generate_json_timeout_is_retried_and_reported(monkeypatch, capsys):
    calls = []

    def post(url, headers, json, timeout):
        calls.append(timeout)
        if len(calls) == 1:
            raise TimeoutError()
        return R(200, ok_body({"summary": "s", "tasks": []}))

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post, exceptions=types.SimpleNamespace(Timeout=TimeoutError)))
    ans, _ = gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "gemini-3.8-flash", timeout=60, thinking="low")
    assert ans["summary"] == "s" and calls == [60, 60]
    err = capsys.readouterr().err
    assert "attempt 1/4" in err and "thinking low" in err and "no answer within 60 s" in err and "answer in" in err


def test_503_backs_off_longer(monkeypatch):
    sleeps, n = [], []

    def post(url, headers, json, timeout):
        n.append(1)
        return R(503, {"error": {"code": 503, "message": "high demand"}}) if len(n) < 3 else R(200, ok_body({"summary": "s", "tasks": []}))

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post, exceptions=types.SimpleNamespace(Timeout=TimeoutError)))
    monkeypatch.setattr(gemini.time, "sleep", sleeps.append)
    gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "gemini-3.8-flash")
    assert sleeps == [15, 30]


def test_fallback_model_used_when_main_model_overloaded(tmp_path, monkeypatch):
    t = tr()
    tried = []

    def fake(system, user, schema, key, model, timeout, thinking, retries):
        tried.append(model)
        if model == "main-model":
            raise gemini.GeminiError("HTTP 503: high demand")
        return answer_for(t), ok_body(answer_for(t))

    monkeypatch.setattr(gemini, "generate_json", fake)
    monkeypatch.setenv("LLM_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_extract.main(["--transcript", str(TRANSCRIPT), "--out", str(out), "--model", "main-model",
                             "--fallback-model", "backup-model"]) == 0
    assert tried == ["main-model", "backup-model"]
    assert '"model": "backup-model"' in (out / "meetingone_demo_001.extract_report.md").read_text(encoding="utf-8")


# ---- DeepInfra client (non-gemini models) ----
def test_deepinfra_model_uses_chat_completions(monkeypatch):
    calls = []

    def post(url, headers, json, timeout):
        calls.append((url, headers, json))
        body = {"choices": [{"finish_reason": "stop", "message": {"content": '```json\n{"summary": "s", "tasks": []}\n```'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        return R(200, body)

    exc = types.SimpleNamespace(Timeout=TimeoutError)
    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post, exceptions=exc))
    ans, raw = gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "deepseek-ai/DeepSeek-V4.1-Flash-1017")
    assert ans == {"summary": "s", "tasks": []} and gemini.parse_answer(raw) == ans
    url, headers, body = calls[0]
    assert url == "https://api.deepinfra.com/v1/openai/chat/completions" and headers["Authorization"] == "Bearer KEY"
    assert body["model"] == "deepseek-ai/DeepSeek-V4.1-Flash-1017" and body["response_format"] == {"type": "json_object"}
    assert '"type": "object"' in body["messages"][0]["content"] and "OBJECT" not in body["messages"][0]["content"]


def test_deepinfra_errors(monkeypatch):
    with pytest.raises(gemini.GeminiError, match="length"):
        gemini.parse_answer({"choices": [{"finish_reason": "length", "message": {"content": "{"}}]})
    with pytest.raises(gemini.GeminiError, match="not valid JSON"):
        gemini.parse_answer({"choices": [{"finish_reason": "stop", "message": {"content": "hello"}}]})


# ---- connection / TLS errors (SSLError seen for real during a Gemini 503 overload) ----
def _ssl_eof():
    import requests
    return requests.exceptions.SSLError("SSLEOFError(8, '[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol')")


def test_ssl_error_is_retried_with_backoff(monkeypatch, capsys):
    import requests
    calls, sleeps = [], []

    def post(url, headers, json, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise _ssl_eof()
        return R(200, ok_body({"summary": "s", "tasks": []}))

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", sleeps.append)
    ans, _ = gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "gemini-3.8-flash")
    assert ans["summary"] == "s" and len(calls) == 2 and sleeps == [4]
    assert "connection error: SSLError" in capsys.readouterr().err


def test_connection_error_on_every_attempt_becomes_gemini_error(monkeypatch):
    import requests
    calls, sleeps = [], []

    def post(url, headers, json, timeout):
        calls.append(1)
        raise _ssl_eof()

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", sleeps.append)
    with pytest.raises(gemini.GeminiError, match="connection error: SSLError"):
        gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, "KEY", "gemini-3.8-flash", retries=3)
    assert len(calls) == 3 and sleeps == [4, 8]  # no sleep after the last attempt


def test_connection_error_ends_as_pipeline_llm_failed(monkeypatch):
    import requests
    from ai.errors import LLM_FAILED, PipelineError
    from ai.llm import pipeline

    tried = []

    def post(url, headers, json, timeout):
        tried.append(url.split("/models/")[1].split(":")[0])
        raise requests.exceptions.ConnectionError("connection reset")

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    with pytest.raises(PipelineError) as ei:
        pipeline.extract_tasks(tr(), api_key="KEY", model="gemini-main", fallback_models=["gemini-backup"], retries=2)
    assert ei.value.code == LLM_FAILED
    assert tried == ["gemini-main", "gemini-main", "gemini-backup", "gemini-backup"]  # fallback model is tried too
    assert all("connection error" in e for e in ei.value.details["errors"])


# ---- each key only goes to the provider that issued it; DeepInfra retries connection errors too ----
GOOGLE_KEY, DI_KEY = "AIzaFAKEgoogle", "di-FAKE-deepinfra"


def _cfg(**env):
    from ai.config import Config
    keys = ("DEEPINFRA_API_KEY", "LLM_API_KEY", "GEMINI_API_KEY", "LLM_MODEL", "LLM_FALLBACK_MODELS")
    saved = {k: os.environ.pop(k, None) for k in keys}
    try:
        os.environ.update(env)
        return Config.from_env(None)
    finally:
        for k in keys:
            os.environ.pop(k, None)
            if saved[k] is not None:
                os.environ[k] = saved[k]


def test_llm_key_for_picks_the_providers_key():
    c = _cfg(DEEPINFRA_API_KEY=DI_KEY, LLM_API_KEY=GOOGLE_KEY)
    assert c.llm_key_for("gemini-4-hydrogen") == GOOGLE_KEY
    assert c.llm_key_for("deepseek-ai/DeepSeek-V4.1-Flash-1017") == DI_KEY
    assert _cfg(GEMINI_API_KEY=GOOGLE_KEY, LLM_API_KEY=DI_KEY).llm_key_for("gemini-x") == GOOGLE_KEY
    # older .env: the DeepInfra key in LLM_API_KEY still works for DeepSeek
    assert _cfg(LLM_API_KEY=DI_KEY).llm_key_for("deepseek-ai/DeepSeek-V4.1-Flash-1017") == DI_KEY
    # a Google key is never sent to DeepInfra
    assert _cfg(LLM_API_KEY=GOOGLE_KEY).llm_key_for("deepseek-ai/DeepSeek-V4.1-Flash-1017") == ""


def test_extract_tasks_sends_each_model_its_own_key(monkeypatch):
    import requests
    from ai.llm import pipeline
    sent = []

    def post(url, headers, json, timeout):
        key = headers.get("x-goog-api-key") or headers.get("Authorization", "").removeprefix("Bearer ")
        sent.append(("google" if "googleapis" in url else "deepinfra", key))
        if "deepinfra" in url:
            return R(503, {"error": "busy"})
        return R(200, ok_body({"summary": "s", "tasks": []}))

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    monkeypatch.setattr("ai.llm.deepinfra.time.sleep", lambda s: None)
    c = _cfg(DEEPINFRA_API_KEY=DI_KEY, LLM_API_KEY=GOOGLE_KEY)
    _, info = pipeline.extract_tasks(tr(), api_key=c.llm_api_key, key_for=c.llm_key_for,
                                     model="deepseek-ai/DeepSeek-V4.1-Flash-1017", fallback_models=["gemini-backup"],
                                     retries=2)
    assert info["model"] == "gemini-backup"
    assert sent == [("deepinfra", DI_KEY), ("deepinfra", DI_KEY), ("google", GOOGLE_KEY)]


def test_model_without_a_usable_key_is_skipped_not_sent_a_foreign_key(monkeypatch):
    import requests
    from ai.errors import INTERNAL_ERROR, PipelineError
    from ai.llm import pipeline
    sent = []

    def post(url, headers, json, timeout):
        sent.append(url)
        return R(200, ok_body({"summary": "s", "tasks": []}))

    monkeypatch.setattr(requests, "post", post)
    c = _cfg(LLM_API_KEY=GOOGLE_KEY)                       # no DEEPINFRA_API_KEY
    _, info = pipeline.extract_tasks(tr(), api_key=c.llm_api_key, key_for=c.llm_key_for,
                                     model="deepseek-ai/DeepSeek-V4.1-Flash-1017", fallback_models=["gemini-backup"])
    assert info["model"] == "gemini-backup" and all("googleapis" in u for u in sent)
    with pytest.raises(PipelineError) as ei:
        pipeline.extract_tasks(tr(), api_key=c.llm_api_key, key_for=c.llm_key_for,
                               model="deepseek-ai/DeepSeek-V4.1-Flash-1017")
    assert ei.value.code == INTERNAL_ERROR and "no LLM API key" in str(ei.value)   # nothing was sent


def test_deepinfra_connection_errors_are_retried_then_become_gemini_error(monkeypatch):
    import requests
    calls, sleeps = [], []

    def post(url, headers, json, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise requests.exceptions.ConnectionError("connection reset by peer")
        if len(calls) == 2:
            raise requests.exceptions.ChunkedEncodingError("Response ended prematurely")
        return R(200, {"choices": [{"finish_reason": "stop", "message": {"content": '{"summary": "s", "tasks": []}'}}]})

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr("ai.llm.deepinfra.time.sleep", sleeps.append)
    ans, _ = gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, DI_KEY, "deepseek-ai/DeepSeek-V4.1-Flash-1017")
    assert ans["summary"] == "s" and len(calls) == 3 and sleeps == [4, 8]

    calls.clear(), sleeps.clear()
    monkeypatch.setattr(requests, "post", lambda *a, **k: (_ for _ in ()).throw(requests.exceptions.SSLError("EOF")))
    with pytest.raises(gemini.GeminiError, match="connection error: SSLError"):
        gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, DI_KEY, "deepseek-ai/DeepSeek-V4.1-Flash-1017",
                             retries=3)
    assert sleeps == [4, 8]


def test_gemini_retries_a_body_cut_mid_transfer(monkeypatch):
    import requests
    calls = []

    def post(url, headers, json, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise requests.exceptions.ChunkedEncodingError("Connection broken: IncompleteRead")
        return R(200, ok_body({"summary": "s", "tasks": []}))

    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    ans, _ = gemini.generate_json("sys", "user", prompt.RESPONSE_SCHEMA, GOOGLE_KEY, "gemini-3.8-flash")
    assert ans["summary"] == "s" and len(calls) == 2
