"""Markdown export of the minutes: access, readiness, banners, unknown values, escaping, sections and labels."""
import re

import pytest

from backend.services import export_md
from backend.tests.conftest import new_client, signup, wav_bytes
from backend.tests.test_review import done, tasks  # noqa: F401 (fixture)

A = "/api/v1"


def export(c, mid, **params):
    return c.get(f"{A}/meetings/{mid}/export.md", params=params)


def test_member_downloads_markdown_with_draft_banner(done):  # noqa: F811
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
    assert "## 1. Biên bản" in md and "## 2. Danh sách việc" in md and "Bản ghi" not in md
    assert "| Chủ trì | Long |" in md and "Long, Vy" in md and "Xuất lúc" in md and " bởi Vy" in md
    doc = tasks(host, mid)
    for t in doc["tasks"]:
        assert export_md.inline(t["title"]) in md
        assert f"· {t['evidence'][0]['segment_id']} ·" in md
    assert "confidence" not in md.lower() and "tự tin" not in md


def test_rejected_left_out_unknowns_shown_and_confirmed(done):  # noqa: F811
    host, mid, vy_id = done["host"], done["mid"], done["vy_id"]
    ids = [t["task_id"] for t in tasks(host, mid)["tasks"]]
    assert len(ids) >= 2
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "rejected", "title": "Việc bị loại XYZ"})
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}",
               json={"assignee": None, "deadline": None, "deadline_text": "tuần sau"})
    md = export(host, mid).text
    assert "Việc bị loại XYZ" not in md
    assert f"({len(ids) - 1})" in md
    assert "*Chưa xác định người phụ trách*" in md and "— (“tuần sau”)" in md

    for tid in ids[1:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": {"user_id": vy_id}})
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 200
    md = export(host, mid, lang="en").text
    assert md.startswith("# Meeting minutes: ") and "AI DRAFT" not in md
    assert "Confirmed by host Long on " in md and "| Approved |" in md and "## 2. Tasks" in md


def test_access_readiness_and_bad_params(app, client, done):  # noqa: F811
    host, mid = done["host"], done["mid"]
    stranger = new_client(app)
    signup(stranger, "x@b.vn", "Xa")
    assert export(stranger, mid).status_code == 404  # not 403: no information leak
    assert new_client(app).get(f"{A}/meetings/{mid}/export.md").status_code == 401
    assert export(host, mid, include="summary,secret").status_code == 422
    assert export(host, mid, include=",").status_code == 422
    assert export(host, mid, lang="fr").status_code == 422

    # transcript only, in fixed order, with times and speaker names
    md = export(host, mid, include="transcript,summary").text
    assert md.index("## 1. Biên bản") < md.index("## 2. Bản ghi") and "Danh sách việc" not in md
    tr = host.get(f"{A}/meetings/{mid}/transcript").json()
    g = tr["segments"][0]
    assert f"**\\[{export_md.clock(g['start_ms'])}\\] " in md and export_md.inline(g["text"]) in md


def test_not_ready_before_done(app, client):
    signup(client, "a@b.vn", "An")
    r = client.post(f"{A}/meetings", files={"file": ("h.wav", wav_bytes(6), "audio/wav")},
                    data={"title": "T", "meeting_date": "2026-11-16"})
    mid = r.json()["meeting_id"]
    app.state.jobs.wait_idle()  # waits for speaker naming: transcript yes, summary/tasks not yet
    assert export(client, mid).json()["error"]["code"] == "not_ready"
    assert export(client, mid, include="transcript").status_code == 200


def test_untrusted_text_cannot_add_structure(done):  # noqa: F811
    host, mid = done["host"], done["mid"]
    tid = tasks(host, mid)["tasks"][0]["task_id"]
    evil = "# Heading | cell <script>alert(1)</script> [x](javascript:alert(1)) &amp;"
    assert host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"title": evil}).status_code == 200
    md = export(host, mid).text
    assert "<script>" not in md and "\\<script\\>" in md
    assert "\\[x\\](javascript" in md and "\\&amp;" in md  # shown as text: no link, no entity
    row = next(x for x in md.splitlines() if x.startswith("| 1 |"))
    assert len(re.findall(r"(?<!\\)\|", row)) == 6  # unescaped pipes: still exactly 5 cells
    assert "\n# Heading" not in md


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


def test_deadline_and_clock():
    assert export_md.deadline("2026-11-25T23:59", None) == "2026-11-25 23:59"
    assert export_md.deadline(None, None) == "—"
    assert export_md.clock(3_725_999) == "01:02:05"
    assert export_md.local_time("2026-11-21T02:12:00.000Z", "Asia/Ho_Chi_Minh") == "2026-11-21 09:12"


def test_every_assignee_and_guest_listed(done):  # noqa: F811
    """D16/D17: a task with several people (an account and a guest) lists all of them, and guests are in the header."""
    host, mid, vy_id = done["host"], done["mid"], done["vy_id"]
    gid = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Cô Hoa"}).json()["guests"][0]["guest_id"]
    tid = tasks(host, mid)["tasks"][0]["task_id"]
    r = host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignees": [{"user_id": vy_id}, {"guest_id": gid}]})
    assert r.status_code == 200, r.text
    md = export(host, mid).text
    assert "| Khách mời | Cô Hoa |" in md
    row = next(line for line in md.splitlines() if line.startswith("| 1 | "))
    assert "Vy, Cô Hoa" in row
