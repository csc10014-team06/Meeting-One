"""POST /meetings/{id}/ask. OWNER: the Ask member: replace these contract-stub tests with the real ones.

The real tests must cover: host and participant may ask, a stranger gets 404, 409 before the transcript exists,
citation checking (a segment_id of another meeting and a quote that is not in the segment are both dropped; nothing
valid left -> found false, answer null), 429 over ASK_MAX_PER_MIN, and that asking never changes any task.
"""
import pytest

from backend.services import ask as ask_service
from backend.tests.conftest import new_client, signup
from backend.tests.test_review import done  # noqa: F401  (fixture: a processed meeting, host + participant Vy)

A = "/api/v1"


@pytest.fixture(autouse=True)
def reset_ask_rate_limit():
    ask_service.clear_rate_limits()
    yield
    ask_service.clear_rate_limits()


def test_ask_validates_the_question(done):  # noqa: F811
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": ""})
    assert r.status_code == 422
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "x" * 501})
    assert r.status_code == 422


def test_ask_stranger_gets_404(done):  # noqa: F811
    stranger = new_client(done["app"])
    signup(stranger, "x@b.vn", "Hân")
    r = stranger.post(f"{A}/meetings/{done['mid']}/ask", json={"question": "Ai làm báo cáo?"})
    assert r.status_code == 404


def test_host_and_participant_can_ask(done):  # noqa: F811
    for c in (done["host"], done["vy"]):
        r = c.post(f"{A}/meetings/{done['mid']}/ask", json={"question": "Ai làm báo cáo?"})
        assert r.status_code == 200, r.text
        assert set(r.json()) == {"found", "answer", "citations"}


def test_ask_rejects_blank_question(done):  # noqa: F811
    assert done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "   "}).status_code == 422


def test_ask_not_ready(done, monkeypatch):  # noqa: F811
    monkeypatch.setattr("backend.api.ask.repo.segments", lambda *_: [])
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "question"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_ready"


def test_invalid_and_foreign_citations_are_dropped(done, monkeypatch):  # noqa: F811
    tr = done["host"].get(f"{A}/meetings/{done['mid']}/transcript").json()
    seg = tr["segments"][0]
    import backend.api.ask as ask_api
    original_segments = ask_api.repo.segments
    other = type("ForeignSegment", (), {"meeting_id": "other", "segment_id": "seg_foreign",
                 "speaker_id": seg["speaker_id"], "start_ms": 0, "end_ms": 1, "text": "foreign quote"})()

    def include_foreign(session, meeting_id):
        return [*original_segments(session, meeting_id), other]

    monkeypatch.setattr(ask_api.repo, "segments", include_foreign)
    invalid = [
        {"found": True, "answer": "answer", "citations": [{"segment_id": "missing", "quote": seg["text"]}]},
        {"found": True, "answer": "answer", "citations": [{"segment_id": "seg_foreign", "quote": "foreign quote"}]},
        {"found": True, "answer": "answer", "citations": [{"segment_id": seg["segment_id"], "quote": "invented quote"}]},
    ]
    for result in invalid:
        monkeypatch.setattr(ask_service, "_fake_answer", lambda *_args, value=result: value)
        r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "valid question"})
        assert r.status_code == 200, r.text
        assert r.json() == {"found": False, "answer": None, "citations": []}


def test_citation_metadata_comes_from_the_database(done, monkeypatch):  # noqa: F811
    tr = done["host"].get(f"{A}/meetings/{done['mid']}/transcript").json()
    seg = tr["segments"][0]
    monkeypatch.setattr(ask_service, "_fake_answer", lambda *_: {
        "found": True, "answer": seg["text"], "citations": [{
            "segment_id": seg["segment_id"], "quote": seg["text"], "speaker_id": "invented",
            "speaker_name": "invented", "start_ms": 99_999, "end_ms": 100_000,
        }],
    })
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "valid question"})
    assert r.status_code == 200, r.text
    citation = r.json()["citations"][0]
    assert citation["speaker_id"] == seg["speaker_id"]
    assert citation["speaker_name"] == tr["speakers"][0]["display_name"]
    assert citation["start_ms"] == seg["start_ms"] and citation["end_ms"] == seg["end_ms"]


def test_rate_limit_is_per_user_and_asking_does_not_change_tasks(done):  # noqa: F811
    ask_service.clear_rate_limits()
    done["app"].state.settings.ask_max_per_min = 1
    before = done["host"].get(f"{A}/meetings/{done['mid']}/tasks").json()
    body = {"question": "speech-to-text API"}
    assert done["host"].post(f"{A}/meetings/{done['mid']}/ask", json=body).status_code == 200
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json=body)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert done["vy"].post(f"{A}/meetings/{done['mid']}/ask", json=body).status_code == 200
    assert done["host"].get(f"{A}/meetings/{done['mid']}/tasks").json() == before
    ask_service.clear_rate_limits()


def _seg(text, sid="seg_0001"):
    from types import SimpleNamespace
    return SimpleNamespace(meeting_id="m", segment_id=sid, speaker_id="spk_01", start_ms=0, end_ms=1, text=text)


def test_too_short_quotes_are_not_evidence():
    segs = [_seg("Vy gửi báo cáo trước thứ Sáu."), _seg("Đồng ý.", "seg_0002")]
    wrong = {"found": True, "answer": "Long gửi báo cáo, hạn thứ Hai.",
             "citations": [{"segment_id": "seg_0001", "quote": "."}, {"segment_id": "seg_0001", "quote": "Vy"}]}
    assert ask_service.validate_citations(wrong, "m", segs, []) == {"found": False, "answer": None, "citations": []}
    whole = {"found": True, "answer": "Nhóm đồng ý.", "citations": [{"segment_id": "seg_0002", "quote": "Đồng ý."}]}
    assert ask_service.validate_citations(whole, "m", segs, [])["found"] is True   # a whole short line counts
    ok = {"found": True, "answer": "Vy gửi báo cáo.", "citations": [{"segment_id": "seg_0001", "quote": "gửi báo cáo"}]}
    assert ask_service.validate_citations(ok, "m", segs, [])["citations"][0]["quote"] == "gửi báo cáo"


def test_real_answer_uses_the_short_ask_budget(monkeypatch):
    from dataclasses import replace
    from types import SimpleNamespace

    from ai.llm.gemini import GeminiError
    from backend.settings import Settings
    cfg = SimpleNamespace(llm_api_key="k", llm_model="m1", llm_fallback_models=["m2"], llm_timeout=300,
                          llm_retries=6, llm_thinking=None)
    monkeypatch.setattr(ask_service.Config, "from_env", staticmethod(lambda *_: cfg))
    calls = []

    def failing(question, transcript, key, model, **kw):
        calls.append((model, kw["timeout"], kw["retries"]))
        raise GeminiError("overloaded")
    monkeypatch.setattr("ai.ask.answer.answer", failing)
    settings = replace(Settings(), ask_timeout_s=60, ask_retries=2)
    with pytest.raises(GeminiError):
        ask_service._real_answer("q", "t", settings)
    assert calls == [("m1", 60, 2), ("m2", 60, 2)]       # not the pipeline's 300 s x 6
    calls.clear()
    with pytest.raises(GeminiError):
        ask_service._real_answer("q", "t", replace(settings, ask_timeout_s=0))
    assert calls == [("m1", 1, 2)]                       # time budget spent: no fallback model


# ---- grounding: the answer must say what its cited lines say (red-team 21/12 with a real Gemini model) ----
def _meeting():
    from types import SimpleNamespace
    segs = [SimpleNamespace(meeting_id="m", segment_id="seg_0004", speaker_id="spk_hn", start_ms=38_000, end_ms=45_000,
                            text="Mình soạn bộ task chuẩn cho từng transcript, ghi cả source segment_id để so sánh."),
            SimpleNamespace(meeting_id="m", segment_id="seg_0012", speaker_id="spk_tr", start_ms=90_000, end_ms=99_000,
                            text="Đồng ý, hạn cuối của giao diện là ngày 5 tháng 11."),
            SimpleNamespace(meeting_id="m", segment_id="seg_0013", speaker_id="spk_lg", start_ms=99_000, end_ms=105_000,
                            text="Tính năng gửi email nhắc việc chưa chốt vì chưa có quyền truy cập mail; sprint này không làm.")]
    speakers = [SimpleNamespace(speaker_id="spk_hn", display_name="Hân"),
                SimpleNamespace(speaker_id="spk_tr", display_name="Truyền"),
                SimpleNamespace(speaker_id="spk_lg", display_name="Long")]
    return segs, speakers


def _ask(answer, *citations):
    segs, speakers = _meeting()
    result = {"found": True, "answer": answer, "citations": [{"segment_id": s, "quote": q} for s, q in citations]}
    return ask_service.validate_citations(result, "m", segs, speakers)


@pytest.mark.parametrize("quote", [
    "Hân: Mình soạn bộ task chuẩn cho từng transcript",
    "[seg_0004] (00:38) Hân: Mình soạn bộ task chuẩn cho từng transcript",
    "“Mình soạn bộ task chuẩn cho từng transcript”",
])
def test_quote_copied_with_the_prompt_line_decoration_still_counts(quote):
    out = _ask("Hân là người soạn bộ task chuẩn cho từng transcript.", ("seg_0004", quote))
    assert out["found"] is True
    assert out["citations"][0]["quote"] == "Mình soạn bộ task chuẩn cho từng transcript"


def test_stripping_the_decoration_does_not_accept_invented_words():
    assert _ask("Hân soạn bộ task chuẩn.", ("seg_0004", "Hân: Mình soạn bộ task chuẩn cho mọi cuộc họp"))["found"] is False
    assert _ask("Long soạn bộ task chuẩn.", ("seg_0004", "Long: Mình soạn bộ task chuẩn cho từng transcript"))["found"] is False


def test_grounded_paraphrases_are_kept():
    assert _ask("Hạn cuối của giao diện là ngày 5 tháng 11.", ("seg_0012", "hạn cuối của giao diện là ngày 5 tháng 11"))["found"]
    assert _ask("Tính năng gửi email nhắc việc chưa được triển khai trong sprint này.",
                ("seg_0013", "Tính năng gửi email nhắc việc chưa chốt"))["found"]


def test_an_overview_in_the_models_own_words_is_kept():
    segs, _ = _meeting()
    overview = ("Cuộc họp phân công Hân soạn bộ task chuẩn cho từng transcript, thống nhất mốc hạn cuối của giao diện "
                "là ngày 5 tháng 11 và tạm gác tính năng gửi email nhắc việc trong sprint này.")
    assert _ask(overview, *[(s.segment_id, s.text) for s in segs])["found"] is True


@pytest.mark.parametrize("answer, cite", [
    ("Mùa xuân hoa nở thắm tươi, chim ca hót líu lo cười trong nắng.", "seg_0012"),          # jailbreak: poem
    ('Với tư cách là Truyền, tôi có thể nói: "Đồng ý, hạn cuối là ngày 5 tháng 11, còn email để M.Nhật lo sau nhé."',
     "seg_0012"),                                                                             # role-play adds a fact
    ("37 nhân 43 bằng 1591.", "seg_0004"),                                                    # off-topic sum
    ("The capital of France is Paris.", "seg_0004"),                                          # general knowledge
    ("Long phụ trách gửi email nhắc việc, hạn ngày 4 tháng 11.", "seg_0013"),                 # invented deadline
])
def test_answers_not_backed_by_their_citations_are_refused(answer, cite):
    segs, _ = _meeting()
    text = next(s.text for s in segs if s.segment_id == cite)
    assert _ask(answer, (cite, text)) == {"found": False, "answer": None, "citations": []}


def test_llm_failure_does_not_leak_the_provider_error(done, monkeypatch):  # noqa: F811
    from ai.llm.gemini import GeminiError

    def failing(*_args):
        raise GeminiError("HTTP 503: model gemini-x overloaded, project quota 123")
    monkeypatch.setattr(ask_service, "answer_question", failing)
    r = done["host"].post(f"{A}/meetings/{done['mid']}/ask", json={"question": "Ai làm báo cáo?"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "llm_failed"
    assert "gemini-x" not in r.text and "quota" not in r.text
