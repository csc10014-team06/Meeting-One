"""GET /search and migration 0003_search_index tests."""
from __future__ import annotations

import sqlite3

from alembic import command
from alembic.config import Config

from backend.db import models as m
from backend.db.session import MIGRATIONS
from backend.tests.conftest import new_client, signup

A = "/api/v1"


def _seed_meeting(
    app,
    *,
    meeting_id: str,
    host_user_id: int,
    meeting_date: str = "2026-11-16",
    title: str | None = "Họp dự án",
    participant_ids: list[int] | None = None,
    include_host_participant: bool = True,
    speakers: list[tuple[str, str | None]] | None = None,
    segments: list[tuple[str, str, int, int, str]] | None = None,
    review_state: str = "in_review",
) -> None:
    with app.state.db.session() as s:
        mt = m.Meeting(
            meeting_id=meeting_id,
            title=title,
            meeting_date=meeting_date,
            audio_path=f"{meeting_id}.wav",
            status="done",
            progress=100,
            host_user_id=host_user_id,
            review_state=review_state,
        )
        parts = []
        if include_host_participant:
            parts.append(m.Participant(meeting_id=meeting_id, user_id=host_user_id, role="host"))
        for pid in participant_ids or []:
            if pid != host_user_id:
                parts.append(m.Participant(meeting_id=meeting_id, user_id=pid, role="member"))
        mt.participants = parts
        s.add(mt)
        s.flush()
        for sp_id, name in speakers or [("spk_01", "Nhật")]:
            s.add(m.Speaker(meeting_id=meeting_id, speaker_id=sp_id, display_name=name))
        s.flush()
        for seg_id, sp_id, start_ms, end_ms, text in segments or []:
            s.add(
                m.Segment(
                    meeting_id=meeting_id,
                    segment_id=seg_id,
                    speaker_id=sp_id,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    text=text,
                )
            )


def test_search_needs_sign_in(client):
    assert client.get(f"{A}/search", params={"q": "ngân sách"}).status_code == 401


def test_search_validates_q(client):
    signup(client, "a@b.vn", "Long")
    assert client.get(f"{A}/search", params={"q": "a"}).status_code == 422
    assert client.get(f"{A}/search", params={"q": "   "}).status_code == 422
    assert client.get(f"{A}/search", params={"q": " a "}).status_code == 422


def test_search_diacritics_and_snippet_shortening(app, client):
    host = signup(client, "host@b.vn", "Long")
    long_text = (
        "Mở đầu cuộc họp chúng ta điểm qua tiến độ tuần vừa rồi của nhóm backend và frontend "
        "trước khi đi vào phần chốt ngân sách dự kiến cho quý tới cùng với Nhật và các bạn "
        "phụ trách kiểm thử tự động trên môi trường staging của toàn hệ thống."
    )
    _seed_meeting(
        app,
        meeting_id="mtg_01",
        host_user_id=host["user_id"],
        speakers=[("spk_01", "N.Nhật"), ("spk_02", None)],
        segments=[
            ("seg_0001", "spk_01", 1000, 3000, "Nhật đề xuất phương án mới."),
            ("seg_0002", "spk_02", 4000, 9000, long_text),
        ],
    )

    r = client.get(f"{A}/search", params={"q": "nhat"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert [it["segment_id"] for it in body["items"]] == ["seg_0001", "seg_0002"]

    first = body["items"][0]
    assert first["speaker_name"] == "N.Nhật"
    assert {"text": "Nhật", "hit": True} in first["snippet"]
    assert "".join(p["text"] for p in first["snippet"]) == "Nhật đề xuất phương án mới."

    second = body["items"][1]
    assert second["speaker_name"] is None
    joined = "".join(p["text"] for p in second["snippet"])
    assert "…" in joined
    assert len(joined) <= 165
    assert {"text": "Nhật", "hit": True} in second["snippet"]
    assert "<mark" not in joined


def test_search_permissions_host_participant_and_stranger(app, client):
    host = signup(client, "host@b.vn", "Long")
    part_c = new_client(app)
    part = signup(part_c, "part@b.vn", "Vy")
    stranger_c = new_client(app)
    stranger = signup(stranger_c, "stranger@b.vn", "Xa")

    # M1: host without explicit participant row, plus one member participant
    _seed_meeting(
        app,
        meeting_id="mtg_mine",
        host_user_id=host["user_id"],
        include_host_participant=False,
        participant_ids=[part["user_id"]],
        segments=[("seg_0001", "spk_01", 1000, 2000, "Chốt ngân sách chung của nhóm.")],
    )
    # M2: stranger's own meeting with the same word
    _seed_meeting(
        app,
        meeting_id="mtg_other",
        host_user_id=stranger["user_id"],
        segments=[("seg_0001", "spk_01", 1000, 2000, "Ngân sách bí mật của người lạ.")],
    )

    r_host = client.get(f"{A}/search", params={"q": "ngan sach"}).json()
    assert r_host["total"] == 1
    assert [it["meeting_id"] for it in r_host["items"]] == ["mtg_mine"]

    r_part = part_c.get(f"{A}/search", params={"q": "ngan sach"}).json()
    assert r_part["total"] == 1
    assert [it["meeting_id"] for it in r_part["items"]] == ["mtg_mine"]

    outsider_c = new_client(app)
    signup(outsider_c, "outsider@b.vn", "Ngoai")
    r_outsider = outsider_c.get(f"{A}/search", params={"q": "ngan sach"}).json()
    assert r_outsider["total"] == 0
    assert r_outsider["items"] == []


def test_search_triggers_on_edit_and_delete_meeting(app, client):
    host = signup(client, "host@b.vn", "Long")
    _seed_meeting(
        app,
        meeting_id="mtg_edit",
        host_user_id=host["user_id"],
        segments=[("seg_0001", "spk_01", 1000, 2000, "Thảo luận về chuỗi cung ứng cũ.")],
    )

    assert client.get(f"{A}/search", params={"q": "cung ung"}).json()["total"] == 1

    # Host edits segment via API -> triggers update FTS5
    r_patch = client.patch(
        f"{A}/meetings/mtg_edit/segments/seg_0001",
        json={"text": "Thảo luận về kế hoạch triển khai mới."},
    )
    assert r_patch.status_code == 200

    assert client.get(f"{A}/search", params={"q": "cung ung"}).json()["total"] == 0
    r_new = client.get(f"{A}/search", params={"q": "ke hoach"}).json()
    assert r_new["total"] == 1
    assert r_new["items"][0]["segment_id"] == "seg_0001"

    # Host deletes meeting -> ON DELETE CASCADE + AFTER DELETE trigger removes FTS5 rows
    r_del = client.delete(f"{A}/meetings/mtg_edit")
    assert r_del.status_code == 204
    r_after_del = client.get(f"{A}/search", params={"q": "ke hoach"}).json()
    assert r_after_del["total"] == 0
    assert r_after_del["items"] == []


def test_search_odd_inputs_never_500(app, client):
    host = signup(client, "host@b.vn", "Long")
    _seed_meeting(
        app,
        meeting_id="mtg_odd",
        host_user_id=host["user_id"],
        segments=[("seg_0001", "spk_01", 1000, 2000, "Báo cáo tuần này rất ổn.")],
    )

    for raw in ['"', '""', "AND", "OR", "NOT", "NEAR(", "*", "***", "-bao", 'a"b', "text:bao", "a\x00b"]:
        r = client.get(f"{A}/search", params={"q": raw})
        assert r.status_code in (200, 422), f"unexpected {r.status_code} for {raw!r}: {r.text}"


def test_search_sort_order_and_pagination(app, client):
    host = signup(client, "host@b.vn", "Long")
    _seed_meeting(
        app,
        meeting_id="mtg_old",
        host_user_id=host["user_id"],
        meeting_date="2026-11-10",
        title="Họp cũ",
        segments=[
            ("seg_0002", "spk_01", 5000, 6000, "Chốt ngân sách phần hai."),
            ("seg_0001", "spk_01", 1000, 2000, "Chốt ngân sách phần một."),
        ],
    )
    _seed_meeting(
        app,
        meeting_id="mtg_new",
        host_user_id=host["user_id"],
        meeting_date="2026-11-18",
        title="Họp mới",
        segments=[
            ("seg_0002", "spk_01", 8000, 9000, "Kiểm tra ngân sách cuối."),
            ("seg_0001", "spk_01", 2000, 3000, "Kiểm tra ngân sách đầu."),
        ],
    )

    p1 = client.get(f"{A}/search", params={"q": "ngan sach", "limit": 2, "offset": 0}).json()
    p2 = client.get(f"{A}/search", params={"q": "ngan sach", "limit": 2, "offset": 2}).json()

    assert p1["total"] == 4 and p1["limit"] == 2 and p1["offset"] == 0
    assert p2["total"] == 4 and p2["limit"] == 2 and p2["offset"] == 2
    ordered = [(it["meeting_id"], it["segment_id"]) for it in p1["items"] + p2["items"]]
    assert ordered == [
        ("mtg_new", "seg_0001"),
        ("mtg_new", "seg_0002"),
        ("mtg_old", "seg_0001"),
        ("mtg_old", "seg_0002"),
    ]


def test_migration_0003_backfills_and_downgrades(tmp_path):
    db_path = tmp_path / "search_mig.db"
    url = f"sqlite:///{db_path.as_posix()}"
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)

    command.upgrade(cfg, "0002")
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("INSERT INTO users (email, password_hash, full_name, display_name) VALUES ('a@b.vn', 'h', 'An', 'An')")
    conn.execute(
        "INSERT INTO meetings (meeting_id, title, meeting_date, audio_path, status, progress, host_user_id) "
        "VALUES ('m_old', 'Cũ', '2026-11-01', 'a.wav', 'done', 100, 1)"
    )
    conn.execute("INSERT INTO speakers (meeting_id, speaker_id, display_name) VALUES ('m_old', 'spk_01', 'Nhật')")
    conn.execute(
        "INSERT INTO segments (meeting_id, segment_id, speaker_id, start_ms, end_ms, text) "
        "VALUES ('m_old', 'seg_0001', 'spk_01', 0, 1000, 'Nhật đã gửi báo cáo')"
    )
    conn.commit()
    conn.close()

    command.upgrade(cfg, "head")
    conn = sqlite3.connect(db_path)
    objs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'trigger')")}
    assert {"segments_fts", "segments_fts_ai", "segments_fts_au", "segments_fts_ad", "segments_edit"} <= objs
    hits = conn.execute("SELECT meeting_id, segment_id FROM segments_fts WHERE segments_fts MATCH '\"nhat\"'").fetchall()
    assert hits == [("m_old", "seg_0001")]
    conn.close()

    command.downgrade(cfg, "0002")
    conn = sqlite3.connect(db_path)
    objs_after = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'trigger')")}
    assert not ({"segments_fts", "segments_fts_ai", "segments_fts_au", "segments_fts_ad"} & objs_after)
    assert "segments_edit" in objs_after
    conn.close()
