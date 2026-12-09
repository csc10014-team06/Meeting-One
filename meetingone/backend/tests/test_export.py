"""Markdown export of the minutes: summary as bullets, tasks by person with deadlines; access, readiness, banners,
unknown values and escaping."""
import re

import pytest

from backend.services import export_md
from backend.tests.conftest import new_client, signup, wav_bytes
from backend.tests.test_review import done, tasks  # noqa: F401 (fixture)

A = "/api/v1"


def export(c, mid, **params):
    return c.get(f"{A}/meetings/{mid}/export.md", params=params)


def test_member_downloads_summary_bullets_and_tasks_by_person(done):  # noqa: F811
    host, vy, mid = done["host"], done["vy"], done["mid"]
    r = export(vy, mid)  # a participant, not only the host
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/markdown")
    assert r.headers["cache-control"] == "private, no-store"
    cd = r.headers["content-disposition"]
    assert cd.startswith('attachment; filename="bien-ban-hop-tuan-3-') and cd.endswith(f'{mid}.md"')
    md = r.text
    assert md.startswith("# Biên bản họp: Họp tuần 3\n")
    assert "BẢN NHÁP AI" in md  # not confirmed yet (D02)
    assert md.index("## Tóm tắt") < md.index("## Phân công công việc")
    summary = md[md.index("## Tóm tắt"):md.index("## Phân công công việc")]
    assert [x for x in summary.splitlines()[1:] if x.strip()] and all(
        x.startswith("- ") for x in summary.splitlines()[1:] if x.strip())  # only bullet points
    doc = tasks(host, mid)
    for t in doc["tasks"]:
        line = next(x for x in md.splitlines() if x.startswith(f"- {export_md.inline(t['title'])} — "))
        assert "Hạn: " in line or "Chưa có hạn" in line
    # nothing else: no header table, evidence, segment ids, status, confidence or transcript
    for gone in ("| Chủ trì", "Bằng chứng", "seg_", "Bản nháp |", "Bản ghi", "Xuất lúc", "confidence", "tự tin"):
        assert gone not in md


def test_rejected_left_out_unknowns_last_and_confirmed(done):  # noqa: F811
    host, mid, vy_id = done["host"], done["mid"], done["vy_id"]
    ids = [t["task_id"] for t in tasks(host, mid)["tasks"]]
    assert len(ids) >= 2
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "rejected", "title": "Việc bị loại XYZ"})
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}",
               json={"assignee": None, "deadline": None, "deadline_text": "tuần sau", "title": "Việc chưa rõ ai"})
    md = export(host, mid).text
    assert "Việc bị loại XYZ" not in md
    assert "- Việc chưa rõ ai — Chưa có hạn (đã nói “tuần sau”)" in md  # never a guessed date
    headings = [x for x in md.splitlines() if x.startswith("### ")]
    assert headings[-1].startswith("### Chưa xác định người phụ trách (")  # the unidentified group comes last

    for tid in ids[1:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": {"user_id": vy_id}})
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 200
    md = export(host, mid, lang="en").text
    assert md.startswith("# Meeting minutes: ") and "AI DRAFT" not in md
    assert "## Summary" in md and "## Tasks by person" in md and f"### Vy ({len(ids) - 1})" in md


def test_access_readiness_and_bad_params(app, client, done):  # noqa: F811
    host, mid = done["host"], done["mid"]
    stranger = new_client(app)
    signup(stranger, "x@b.vn", "Xa")
    assert export(stranger, mid).status_code == 404  # not 403: no information leak
    assert new_client(app).get(f"{A}/meetings/{mid}/export.md").status_code == 401
    assert export(host, mid, lang="fr").status_code == 422
    # there are no options any more: an old `include` is ignored, the document is always the same
    assert export(host, mid, include="transcript").text == export(host, mid).text


def test_not_ready_before_done(app, client):
    signup(client, "a@b.vn", "An")
    r = client.post(f"{A}/meetings", files={"file": ("h.wav", wav_bytes(6), "audio/wav")},
                    data={"title": "T", "meeting_date": "2026-11-16"})
    mid = r.json()["meeting_id"]
    app.state.jobs.wait_idle()  # waits for speaker naming: transcript yes, summary/tasks not yet
    assert export(client, mid).json()["error"]["code"] == "not_ready"


def test_untrusted_text_cannot_add_structure(done):  # noqa: F811
    host, mid = done["host"], done["mid"]
    tid = tasks(host, mid)["tasks"][0]["task_id"]
    evil = "# Heading\n- item <script>alert(1)</script> [x](javascript:alert(1)) &amp;"
    assert host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"title": evil}).status_code == 200
    md = export(host, mid).text
    assert "<script>" not in md and "\\<script\\>" in md
    assert "\\[x\\](javascript" in md and "\\&amp;" in md  # shown as text: no link, no entity
    assert "- \\# Heading - item" in md  # one list item, the newline is gone
    assert "\n# Heading" not in md and "\n- item" not in md


@pytest.mark.parametrize("text,want", [
    ("a|b", "a\\|b"), ("# h", "\\# h"), ("- x", "\\- x"), ("1. x", "1\\. x"), ("> q", "\\> q"),
    ("segment_id", "segment_id"), ("_em_", "\\_em\\_"), ("line1\nline2", "line1 line2"), ("<b>", "\\<b\\>"),
    ("R&D", "R&D"), ("&lt;", "\\&lt;"), (None, ""),
])
def test_inline_escape(text, want):
    assert export_md.inline(text) == want


def test_slug_is_safe_ascii():
    assert export_md.slug("Họp Đội ../../etc/passwd \"x\"", "m_01") == "bien-ban-hop-doi-etc-passwd-x-m_01"
    assert export_md.slug(None, "a/b\"c") == "bien-ban-abc"


def test_summary_points():
    f = export_md.summary_points
    assert f(None) == [] and f("  \n") == []
    # prose -> one point per sentence; names with a dot, dates and known abbreviations are not cut
    assert f("Nhóm họp ngày 19/12. M.Nhật demo ở TP. Hồ Chí Minh. Xong API? Hết") == [
        "Nhóm họp ngày 19/12.", "M.Nhật demo ở TP. Hồ Chí Minh.", "Xong API?", "Hết"]
    assert f("Giao cho Vy. tiếp tục chữ thường") == ["Giao cho Vy. tiếp tục chữ thường"]
    # one point per line; existing markers are dropped
    assert f("- Một\n• Hai\n\n2) Ba\n3. Bốn") == ["Một", "Hai", "Ba", "Bốn"]


def _t(title, people, deadline=None, status="draft", text=None):
    return {"title": title, "status": status, "deadline": deadline, "deadline_text": text,
            "assignees": people, "assignee": people[0] if people else {"display_name": None}}


def test_tasks_by_person():
    vy = {"user_id": 2, "guest_id": None, "display_name": "Vy"}
    an = {"user_id": 3, "guest_id": None, "display_name": "an"}
    hoa = {"user_id": None, "guest_id": 7, "display_name": "Cô Hoa"}
    nobody = {"user_id": None, "guest_id": None, "speaker_id": "spk_02", "display_name": None}
    groups = export_md.tasks_by_person([
        _t("A", [vy, hoa], "2026-11-20T23:59"),
        _t("B", [vy], None),
        _t("C", [vy], "2026-11-18T09:00"),
        _t("D", [nobody]),
        _t("E", []),
        _t("F", [an], status="rejected"),
        _t("G", [an, an]),
    ])
    names = [n for n, _ in groups]
    assert names == ["an", "Cô Hoa", "Vy", None]  # by name, case ignored; unidentified last
    by = {n: [t["title"] for t in ts] for n, ts in groups}
    assert by["Vy"] == ["C", "A", "B"]  # by deadline, none last
    assert by["Cô Hoa"] == ["A"] and by["an"] == ["G"] and by[None] == ["D", "E"]  # F rejected, G once


def test_due_never_guesses():
    assert export_md.due({"deadline": "2026-11-25T23:59", "deadline_text": "thứ tư"}, "vi") == "Hạn: 25/11/2026"  # day only (D10)
    assert export_md.due({"deadline": "2026-11-25T17:00"}, "en") == "Due: 2026-11-25 17:00"
    assert export_md.due({"deadline": "2026-11-25T17:00"}, "vi") == "Hạn: 25/11/2026 17:00"
    assert export_md.due({"deadline": None, "deadline_text": "tuần sau"}, "vi") == "Chưa có hạn (đã nói “tuần sau”)"
    assert export_md.due({"deadline": None, "deadline_text": " "}, "en") == "No deadline"


def test_every_assignee_listed(done):  # noqa: F811
    """D16/D17: a task with an account and a guest is listed under each of them."""
    host, mid, vy_id = done["host"], done["mid"], done["vy_id"]
    gid = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Cô Hoa"}).json()["guests"][0]["guest_id"]
    t0 = tasks(host, mid)["tasks"][0]
    r = host.patch(f"{A}/meetings/{mid}/tasks/{t0['task_id']}", json={"assignees": [{"user_id": vy_id}, {"guest_id": gid}]})
    assert r.status_code == 200, r.text
    md = export(host, mid).text
    item = f"- {export_md.inline(t0['title'])} — "
    hoa = md[md.index("### Cô Hoa (1)"):]
    assert hoa.split("\n### ")[0].count(item) == 1
    vy = md[md.index("### Vy ("):]
    assert vy.split("\n### ")[0].count(item) == 1
