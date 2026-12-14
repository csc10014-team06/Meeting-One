"""Planned meetings (D20): CRUD, visibility/roles, validation, Meet link creation, and e-mail outbox rules."""
from __future__ import annotations

import datetime as dt
import sqlite3
from dataclasses import replace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.api import plans
from backend.app import create_app
from backend.db import models as m
from backend.services import mail, meet, storage
from backend.services.mail import Mailer
from backend.services.pipeline_adapter import FakeAdapter
from backend.settings import Settings
from backend.tests.conftest import new_client, signup, wav_bytes

A = "/api/v1"
VN = ZoneInfo("Asia/Ho_Chi_Minh")


def _future_slot(hours_ahead: float = 48, duration_minutes: int = 90) -> tuple[str, str]:
    now_vn = dt.datetime.now(VN)
    start = (now_vn + dt.timedelta(hours=hours_ahead)).replace(second=0, microsecond=0)
    end = start + dt.timedelta(minutes=duration_minutes)
    return start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")


def _cfg_on(settings: Settings, *, mail_on: bool = True, meet_on: bool = False, private_directory: bool = False) -> Settings:
    extra: dict = {"private_directory": private_directory}
    if mail_on:
        extra.update(
            smtp_host="smtp.example.net",
            smtp_port=587,
            smtp_user="bot@meetingone.vn",
            smtp_password="pw",
            mail_from="noreply@meetingone.vn",
            app_url="https://app.meetingone.vn",
        )
    if meet_on:
        extra.update(
            google_client_id="cid",
            google_client_secret="csec",
            google_refresh_token="rtok",
        )
    return replace(settings, **extra)


def _outbox(app) -> list[m.EmailOutbox]:
    with app.state.db.session() as s:
        return list(s.execute(select(m.EmailOutbox).order_by(m.EmailOutbox.email_id)).scalars())


def test_create_list_get_edit_cancel_and_roles(settings):
    app = create_app(settings, FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        att_c = new_client(app)
        att_u = signup(att_c, "att@b.vn", "Vy")
        mem_c = new_client(app)
        mem_u = signup(mem_c, "mem@b.vn", "Hân")
        stranger_c = new_client(app)
        signup(stranger_c, "str@b.vn", "An")

        proj = org.post(f"{A}/projects", json={"name": "CS252", "member_ids": [mem_u["user_id"]]}).json()
        pid = proj["project_id"]

        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=90)
        s2, e2 = _future_slot(hours_ahead=72, duration_minutes=60)
        s3, e3 = _future_slot(hours_ahead=24, duration_minutes=60)

        # Organizer is automatically included and attendee_ids are de-duplicated.
        r = org.post(
            f"{A}/meeting-plans",
            json={
                "title": "  Họp Sprint 1  ",
                "agenda": "  Chốt API  ",
                "project_id": pid,
                "starts_at": s1,
                "ends_at": e1,
                "attendee_ids": [att_u["user_id"], att_u["user_id"], org_u["user_id"]],
                "meet_url": "",
            },
        )
        assert r.status_code == 201, r.text
        p1 = r.json()
        assert p1["title"] == "Họp Sprint 1"
        assert p1["agenda"] == "Chốt API"
        assert p1["meet_url"] is None
        assert p1["meet_state"] == "none"
        assert p1["meet_error"] is None
        assert p1["meeting_id"] is None
        assert p1["status"] == "planned"
        assert p1["my_role"] == "organizer"
        assert p1["project"]["project_id"] == pid
        assert [u["display_name"] for u in p1["attendees"]] == ["Long", "Vy"]

        # Two more plans for sorting and filtering (one without project, one cancelled).
        p2 = org.post(
            f"{A}/meeting-plans",
            json={"title": "Họp sau", "starts_at": s2, "ends_at": e2, "attendee_ids": [att_u["user_id"]]},
        ).json()
        p3 = org.post(
            f"{A}/meeting-plans",
            json={"title": "Họp sớm (huỷ)", "project_id": pid, "starts_at": s3, "ends_at": e3},
        ).json()
        assert org.post(f"{A}/meeting-plans/{p3['plan_id']}/cancel").status_code == 200

        # Visibility + my_role
        assert org.get(f"{A}/meeting-plans/{p1['plan_id']}").json()["my_role"] == "organizer"
        assert att_c.get(f"{A}/meeting-plans/{p1['plan_id']}").json()["my_role"] == "attendee"
        assert mem_c.get(f"{A}/meeting-plans/{p1['plan_id']}").json()["my_role"] == "member"
        assert stranger_c.get(f"{A}/meeting-plans/{p1['plan_id']}").status_code == 404

        # Default list hides cancelled; include_cancelled=true shows it sorted by starts_at
        items = org.get(f"{A}/meeting-plans").json()["items"]
        assert [x["plan_id"] for x in items] == [p1["plan_id"], p2["plan_id"]]
        all_items = org.get(f"{A}/meeting-plans", params={"include_cancelled": "true"}).json()["items"]
        assert [x["plan_id"] for x in all_items] == [p3["plan_id"], p1["plan_id"], p2["plan_id"]]
        assert all_items[0]["status"] == "cancelled"

        # Filters: project_id, include_cancelled, from, to
        proj_items = mem_c.get(f"{A}/meeting-plans", params={"project_id": pid}).json()["items"]
        assert [x["plan_id"] for x in proj_items] == [p1["plan_id"]]
        proj_all = mem_c.get(f"{A}/meeting-plans", params={"project_id": pid, "include_cancelled": "true"}).json()["items"]
        assert [x["plan_id"] for x in proj_all] == [p3["plan_id"], p1["plan_id"]]

        d1 = s1[:10]
        ranged = org.get(f"{A}/meeting-plans", params={"from": d1, "to": d1}).json()["items"]
        assert p1["plan_id"] in [x["plan_id"] for x in ranged]
        assert p2["plan_id"] not in [x["plan_id"] for x in ranged]

        # Permissions on PATCH / cancel / meet-link: stranger 404, attendee & project member 403
        for c in (att_c, mem_c):
            assert c.patch(f"{A}/meeting-plans/{p1['plan_id']}", json={"title": "X"}).status_code == 403
            assert c.post(f"{A}/meeting-plans/{p1['plan_id']}/cancel").status_code == 403
            assert c.post(f"{A}/meeting-plans/{p1['plan_id']}/meet-link").status_code == 403
        assert stranger_c.patch(f"{A}/meeting-plans/{p1['plan_id']}", json={"title": "X"}).status_code == 404
        assert stranger_c.post(f"{A}/meeting-plans/{p1['plan_id']}/cancel").status_code == 404
        assert stranger_c.post(f"{A}/meeting-plans/{p1['plan_id']}/meet-link").status_code == 404

        # Cancelled plan cannot be edited, cancelled again, or given a meet link -> 409
        assert org.patch(f"{A}/meeting-plans/{p3['plan_id']}", json={"title": "New"}).status_code == 409
        assert org.post(f"{A}/meeting-plans/{p3['plan_id']}/cancel").status_code == 409
        assert org.post(f"{A}/meeting-plans/{p3['plan_id']}/meet-link").status_code == 409

        # Started plan cannot be edited or cancelled -> 409
        past_start = (dt.datetime.now(VN) - dt.timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
        with app.state.db.session() as s:
            s.get(m.MeetingPlan, p2["plan_id"]).starts_at = past_start
        assert org.patch(f"{A}/meeting-plans/{p2['plan_id']}", json={"title": "Late"}).status_code == 409
        assert org.post(f"{A}/meeting-plans/{p2['plan_id']}/cancel").status_code == 409
        assert org.post(f"{A}/meeting-plans/{p2['plan_id']}/meet-link").status_code == 409

        # Mail off -> no rows ever queued
        assert _outbox(app) == []


def test_validation_rules_and_private_directory(settings):
    cfg = _cfg_on(settings, mail_on=False, private_directory=True)
    app = create_app(cfg, FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        known_c = new_client(app)
        known_u = signup(known_c, "known@b.vn", "Vy")
        hidden_c = new_client(app)
        hidden_u = signup(hidden_c, "hidden@b.vn", "An")
        other_c = new_client(app)
        signup(other_c, "other@b.vn", "Hân")

        # Introduce known_u via exact email search, create a project owned by other_c
        assert org.get(f"{A}/users", params={"q": "known@b.vn"}).status_code == 200
        other_proj = other_c.post(f"{A}/projects", json={"name": "Private"}).json()
        s_ok, e_ok = _future_slot(hours_ahead=48, duration_minutes=60)

        # Bad title / agenda
        assert org.post(f"{A}/meeting-plans", json={"title": "   ", "starts_at": s_ok, "ends_at": e_ok}).status_code == 422
        assert org.post(f"{A}/meeting-plans", json={"title": "x" * 201, "starts_at": s_ok, "ends_at": e_ok}).status_code == 422
        assert org.post(
            f"{A}/meeting-plans", json={"title": "Ok", "agenda": "a" * 2001, "starts_at": s_ok, "ends_at": e_ok}
        ).status_code == 422

        # Bad starts_at / ends_at format, past, reversed, > 8h
        past_s, past_e = _future_slot(hours_ahead=-2, duration_minutes=60)
        assert org.post(f"{A}/meeting-plans", json={"title": "Ok", "starts_at": "2099-12-20", "ends_at": e_ok}).status_code == 422
        assert org.post(f"{A}/meeting-plans", json={"title": "Ok", "starts_at": "2099-02-30T10:00", "ends_at": e_ok}).status_code == 422
        assert org.post(f"{A}/meeting-plans", json={"title": "Ok", "starts_at": past_s, "ends_at": past_e}).status_code == 422
        assert org.post(f"{A}/meeting-plans", json={"title": "Ok", "starts_at": e_ok, "ends_at": s_ok}).status_code == 422
        s8, e_over = _future_slot(hours_ahead=48, duration_minutes=8 * 60 + 1)
        assert org.post(f"{A}/meeting-plans", json={"title": "Ok", "starts_at": s8, "ends_at": e_over}).status_code == 422
        _, e8 = _future_slot(hours_ahead=48, duration_minutes=8 * 60)
        assert org.post(f"{A}/meeting-plans", json={"title": "8h", "starts_at": s8, "ends_at": e8}).status_code == 201

        # Bad meet_url
        for bad_url in (
            "javascript:alert(1)",
            "https://meet.google.com.evil.com/x",
            "http://meet.google.com/abc-defg-hij",
            "https://meet.google.com/abc def",
            'https://meet.google.com/abc?q="x"',
        ):
            r = org.post(
                f"{A}/meeting-plans",
                json={"title": "Ok", "starts_at": s_ok, "ends_at": e_ok, "meet_url": bad_url},
            )
            assert r.status_code == 422, bad_url
            assert r.json()["error"]["details"]["field"] == "meet_url"

        # Valid meet_url with query
        r_ok = org.post(
            f"{A}/meeting-plans",
            json={
                "title": "Valid URL",
                "starts_at": s_ok,
                "ends_at": e_ok,
                "meet_url": "https://meet.google.com/abc-defg-hij?authuser=0",
                "attendee_ids": [known_u["user_id"]],
            },
        )
        assert r_ok.status_code == 201
        plan_id = r_ok.json()["plan_id"]

        # Project membership -> 422 field project_id
        r_proj = org.post(
            f"{A}/meeting-plans",
            json={"title": "Ok", "starts_at": s_ok, "ends_at": e_ok, "project_id": other_proj["project_id"]},
        )
        assert r_proj.status_code == 422 and r_proj.json()["error"]["details"]["field"] == "project_id"

        # Unknown / hidden attendees -> 422 field attendee_ids
        assert org.post(
            f"{A}/meeting-plans", json={"title": "Ok", "starts_at": s_ok, "ends_at": e_ok, "attendee_ids": [9999]}
        ).status_code == 422
        assert org.post(
            f"{A}/meeting-plans",
            json={"title": "Ok", "starts_at": s_ok, "ends_at": e_ok, "attendee_ids": [hidden_u["user_id"]]},
        ).status_code == 422
        assert org.post(
            f"{A}/meeting-plans",
            json={"title": "Ok", "starts_at": s_ok, "ends_at": e_ok, "attendee_ids": list(range(100, 151))},
        ).status_code == 422

        # Explicit null in PATCH for required fields -> 422
        for field in ("title", "starts_at", "ends_at", "attendee_ids"):
            assert org.patch(f"{A}/meeting-plans/{plan_id}", json={field: None}).status_code == 422

        # PATCH with a newly added hidden user -> 422, while keeping existing attendees works
        assert org.patch(
            f"{A}/meeting-plans/{plan_id}", json={"attendee_ids": [known_u["user_id"], hidden_u["user_id"]]}
        ).status_code == 422
        # Add hidden_u directly as an existing attendee, then PATCH title without changing attendee_ids -> 200
        with app.state.db.session() as s:
            s.add(m.MeetingPlanAttendee(plan_id=plan_id, user_id=hidden_u["user_id"]))
        assert org.patch(
            f"{A}/meeting-plans/{plan_id}",
            json={"title": "Edited", "attendee_ids": [org_u["user_id"], known_u["user_id"], hidden_u["user_id"]]},
        ).status_code == 200


def test_email_rules_create_patch_cancel_and_reminders(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _cfg_on(settings, mail_on=True, meet_on=False)
    app = create_app(cfg, FakeAdapter(delay=0))

    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        vy_c = new_client(app)
        vy_u = signup(vy_c, "vy@b.vn", "Vy")
        han_c = new_client(app)
        han_u = signup(han_c, "han@b.vn", "Hân")
        proj = org.post(f"{A}/projects", json={"name": "P1"}).json()

        # 1) Less than 1 h before start -> invitation only, no reminder
        s_soon, e_soon = _future_slot(hours_ahead=0.5, duration_minutes=30)
        soon = org.post(
            f"{A}/meeting-plans",
            json={"title": "Họp gấp", "starts_at": s_soon, "ends_at": e_soon, "attendee_ids": [vy_u["user_id"]]},
        ).json()
        rows = _outbox(app)
        assert len(rows) == 2  # org + vy invitations only
        assert all(r.plan_id == soon["plan_id"] and "Lời mời họp: Họp gấp" in r.subject for r in rows)
        exp_expected = mail._iso(dt.datetime.strptime(s_soon, "%Y-%m-%dT%H:%M").replace(tzinfo=VN).astimezone(dt.timezone.utc))
        assert all(r.expires_at == exp_expected for r in rows)
        assert "Link Meet sẽ được gửi sau" in rows[0].body_text

        # Clear outbox for clean assertions on main plan
        with app.state.db.session() as s:
            for row in s.execute(select(m.EmailOutbox)).scalars():
                s.delete(row)

        # 2) Create far future plan -> 1 invite + 1 reminder per person at start - 1h
        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=90)
        plan = org.post(
            f"{A}/meeting-plans",
            json={
                "title": "Họp tuần 1",
                "agenda": "Dòng 1\nDòng 2",
                "starts_at": s1,
                "ends_at": e1,
                "attendee_ids": [vy_u["user_id"]],
            },
        ).json()
        pid = plan["plan_id"]
        rows = _outbox(app)
        assert len(rows) == 4  # 2 invites + 2 reminders
        invites = [r for r in rows if "Lời mời họp:" in r.subject]
        reminders = [r for r in rows if "Sắp họp lúc " in r.subject]
        assert len(invites) == 2 and len(reminders) == 2
        expected_remind_at = mail._iso(
            dt.datetime.strptime(s1, "%Y-%m-%dT%H:%M").replace(tzinfo=VN).astimezone(dt.timezone.utc)
            - dt.timedelta(minutes=60)
        )
        assert all(r.next_try_at == expected_remind_at for r in reminders)

        # 3) No-op PATCH and project-only PATCH -> queue untouched
        before_ids = [r.email_id for r in _outbox(app)]
        assert org.patch(f"{A}/meeting-plans/{pid}", json={"title": "Họp tuần 1"}).status_code == 200
        assert org.patch(f"{A}/meeting-plans/{pid}", json={"project_id": proj["project_id"]}).status_code == 200
        assert [r.email_id for r in _outbox(app)] == before_ids

        # 4) Attendee-only change while Vy's invitation is sent and Long's invitation is still unsent:
        # Mark Vy's invitation as sent; keep Long's unsent. Add Hân, keep Long & Vy.
        with app.state.db.session() as s:
            vy_inv = next(r for r in s.execute(select(m.EmailOutbox)).scalars()
                          if r.user_id == vy_u["user_id"] and "Lời mời họp:" in r.subject)
            vy_inv.sent_at = mail._iso(dt.datetime.now(dt.timezone.utc))
        assert org.patch(
            f"{A}/meeting-plans/{pid}",
            json={"attendee_ids": [vy_u["user_id"], han_u["user_id"]]},
        ).status_code == 200
        unsent = [r for r in _outbox(app) if r.sent_at is None]
        # Unsent should be: Long invite (preserved!), Hân invite (new), + 3 reminders (Long, Vy, Hân). No "changed" email!
        assert sorted((r.user_id, r.subject) for r in unsent) == sorted([
            (org_u["user_id"], "[MeetingOne] Lời mời họp: Họp tuần 1"),
            (han_u["user_id"], "[MeetingOne] Lời mời họp: Họp tuần 1"),
            (org_u["user_id"], f"[MeetingOne] Sắp họp lúc {s1[11:]}: Họp tuần 1"),
            (vy_u["user_id"], f"[MeetingOne] Sắp họp lúc {s1[11:]}: Họp tuần 1"),
            (han_u["user_id"], f"[MeetingOne] Sắp họp lúc {s1[11:]}: Họp tuần 1"),
        ])

        # 5) Time + title change + remove Hân while Long's AND Hân's invites are STILL unsent, Vy's was sent:
        # Hân's invitation was unsent, so Hân receives NO "removed" e-mail.
        s2, e2 = _future_slot(hours_ahead=72, duration_minutes=60)
        assert org.patch(
            f"{A}/meeting-plans/{pid}",
            json={"title": "Họp tuần 2", "starts_at": s2, "ends_at": e2, "attendee_ids": [vy_u["user_id"]]},
        ).status_code == 200
        unsent = [r for r in _outbox(app) if r.sent_at is None]
        # Long -> invited (new title), Vy -> changed (new title), + 2 new reminders (Long & Vy at s2 - 1h); no removed for Hân!
        assert len(unsent) == 4
        by_user_kind = {(r.user_id, r.kind): r for r in unsent}
        assert by_user_kind[(org_u["user_id"], "invite")].subject == "[MeetingOne] Lời mời họp: Họp tuần 2"
        assert by_user_kind[(vy_u["user_id"], "changed")].subject == "[MeetingOne] Lịch họp thay đổi: Họp tuần 2"
        assert all(r.kind != "removed" for r in unsent)

        new_rems = [r for r in unsent if r.kind == "reminder"]
        expected_remind_2 = mail._iso(
            dt.datetime.strptime(s2, "%Y-%m-%dT%H:%M").replace(tzinfo=VN).astimezone(dt.timezone.utc)
            - dt.timedelta(minutes=60)
        )
        assert len(new_rems) == 2 and all(r.next_try_at == expected_remind_2 for r in new_rems)

        # 5b) Re-add Hân, mark Hân's invitation as sent, then remove Hân -> gets "removed" with OLD title/time
        assert org.patch(
            f"{A}/meeting-plans/{pid}",
            json={"attendee_ids": [vy_u["user_id"], han_u["user_id"]]},
        ).status_code == 200
        with app.state.db.session() as s:
            han_inv = next(r for r in s.execute(select(m.EmailOutbox)).scalars()
                           if r.user_id == han_u["user_id"] and r.kind == "invite" and r.sent_at is None)
            han_inv.sent_at = mail._iso(dt.datetime.now(dt.timezone.utc))
        s3, e3 = _future_slot(hours_ahead=96, duration_minutes=60)
        assert org.patch(
            f"{A}/meeting-plans/{pid}",
            json={"title": "Họp tuần 3", "starts_at": s3, "ends_at": e3, "attendee_ids": [vy_u["user_id"]]},
        ).status_code == 200
        unsent = [r for r in _outbox(app) if r.sent_at is None]
        rem_han = next(r for r in unsent if r.user_id == han_u["user_id"] and r.kind == "removed")
        assert rem_han.subject == "[MeetingOne] Bạn không còn trong lịch họp: Họp tuần 2"
        assert "Link Meet" not in rem_han.body_text and "Vào Google Meet" not in rem_han.body_text
        old_d = dt.datetime.strptime(s2, "%Y-%m-%dT%H:%M").strftime("%d/%m/%Y")
        assert old_d in rem_han.body_text

        # 6) Cancel -> drops the replaced rows and queues cancelled email (no Meet row/button); Hân's notice is kept
        assert org.post(f"{A}/meeting-plans/{pid}/cancel").status_code == 200
        unsent = [r for r in _outbox(app) if r.sent_at is None and r.email_id != rem_han.email_id]
        assert len(unsent) == 2 and rem_han.email_id in {r.email_id for r in _outbox(app)}
        assert all(r.kind == "cancelled" and r.subject == "[MeetingOne] Đã huỷ lịch họp: Họp tuần 3" for r in unsent)
        assert all("Link Meet" not in r.body_text and "Vào Google Meet" not in r.body_text for r in unsent)


def test_meet_integration_failures_meet_link_endpoint_and_no_db_lock(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _cfg_on(settings, mail_on=True, meet_on=True)
    app = create_app(cfg, FakeAdapter(delay=0))
    db_path = cfg.data_dir / "meetingone.db"

    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        vy_c = new_client(app)
        vy_u = signup(vy_c, "vy@b.vn", "Vy")
        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=60)

        # 1) Fake create_link writes from a SECOND sqlite3 connection to prove no transaction is open.
        def fake_create_ok(_cfg):
            conn = sqlite3.connect(db_path, timeout=0.1)
            try:
                conn.execute("UPDATE users SET full_name = 'Long Updated' WHERE user_id = ?", (org_u["user_id"],))
                conn.commit()
            finally:
                conn.close()
            return "https://meet.google.com/ok-link-123"

        monkeypatch.setattr(meet, "create_link", fake_create_ok)
        r = org.post(
            f"{A}/meeting-plans",
            json={"title": "Meet OK", "starts_at": s1, "ends_at": e1, "attendee_ids": [vy_u["user_id"]]},
        )
        assert r.status_code == 201, r.text
        p_ok = r.json()
        assert p_ok["meet_url"] == "https://meet.google.com/ok-link-123"
        assert p_ok["meet_state"] == "created"
        assert p_ok["meet_error"] is None
        assert any("https://meet.google.com/ok-link-123" in row.body_text and "Vào Google Meet" in row.body_text
                   for row in _outbox(app))
        # /meet-link on a plan that already has one -> 409
        assert org.post(f"{A}/meeting-plans/{p_ok['plan_id']}/meet-link").status_code == 409

        # 2) Meet failure on POST -> 201 with meet_url null; then /meet-link -> 503 when failing, 200 when ok
        def fake_create_fail(_cfg):
            raise meet.MeetError("token step: HTTP 400")

        monkeypatch.setattr(meet, "create_link", fake_create_fail)
        r2 = org.post(
            f"{A}/meeting-plans",
            json={"title": "Meet Retry", "starts_at": s1, "ends_at": e1, "attendee_ids": [vy_u["user_id"]]},
        )
        assert r2.status_code == 201
        p2 = r2.json()
        assert p2["meet_url"] is None
        assert p2["meet_state"] == "failed"
        assert p2["meet_error"] == "token step: HTTP 400"

        # Mark Vy's invitation sent, keep Long's unsent, verify 503 when create_link still fails and failed state persists
        with app.state.db.session() as s:
            vy_inv = next(row for row in s.execute(select(m.EmailOutbox)).scalars()
                          if row.plan_id == p2["plan_id"] and row.user_id == vy_u["user_id"] and row.kind == "invite")
            vy_inv.sent_at = mail._iso(dt.datetime.now(dt.timezone.utc))

        monkeypatch.setattr(meet, "create_link", lambda _cfg: (_ for _ in ()).throw(meet.MeetError("space step: HTTP 500")))
        r_fail = org.post(f"{A}/meeting-plans/{p2['plan_id']}/meet-link")
        assert r_fail.status_code == 503
        assert r_fail.json()["error"]["code"] == "meet_failed"
        p2_after_fail = org.get(f"{A}/meeting-plans/{p2['plan_id']}").json()
        assert p2_after_fail["meet_state"] == "failed"
        assert p2_after_fail["meet_error"] == "space step: HTTP 500"

        # Now create_link succeeds AND we verify no open transaction in /meet-link too
        def fake_create_link_2(_cfg):
            conn = sqlite3.connect(db_path, timeout=0.1)
            try:
                conn.execute("UPDATE meeting_plans SET title = 'Meet Retry' WHERE plan_id = ?", (p2["plan_id"],))
                conn.commit()
            finally:
                conn.close()
            return "https://meet.google.com/new-link-456"

        monkeypatch.setattr(meet, "create_link", fake_create_link_2)
        r_fixed = org.post(f"{A}/meeting-plans/{p2['plan_id']}/meet-link")
        assert r_fixed.status_code == 200
        assert r_fixed.json()["meet_url"] == "https://meet.google.com/new-link-456"
        assert r_fixed.json()["meet_state"] == "created"
        assert r_fixed.json()["meet_error"] is None

        unsent_p2 = [row for row in _outbox(app) if row.plan_id == p2["plan_id"] and row.sent_at is None]
        assert {(row.user_id, row.subject) for row in unsent_p2} == {
            (org_u["user_id"], "[MeetingOne] Lời mời họp: Meet Retry"),
            (vy_u["user_id"], "[MeetingOne] Lịch họp thay đổi: Meet Retry"),
            (org_u["user_id"], f"[MeetingOne] Sắp họp lúc {s1[11:]}: Meet Retry"),
            (vy_u["user_id"], f"[MeetingOne] Sắp họp lúc {s1[11:]}: Meet Retry"),
        }

        # 3) If plan gets cancelled during create_link -> /meet-link returns 409
        monkeypatch.setattr(meet, "create_link", fake_create_fail)
        p3 = org.post(f"{A}/meeting-plans", json={"title": "Race", "starts_at": s1, "ends_at": e1}).json()

        def cancel_midway(_cfg):
            conn = sqlite3.connect(db_path, timeout=0.1)
            try:
                conn.execute("UPDATE meeting_plans SET status = 'cancelled' WHERE plan_id = ?", (p3["plan_id"],))
                conn.commit()
            finally:
                conn.close()
            return "https://meet.google.com/race-789"

        monkeypatch.setattr(meet, "create_link", cancel_midway)
        assert org.post(f"{A}/meeting-plans/{p3['plan_id']}/meet-link").status_code == 409

    # 4) Meet not configured -> /meet-link returns 503 meet_failed
    cfg_no_meet = _cfg_on(settings, mail_on=False, meet_on=False)
    app2 = create_app(cfg_no_meet, FakeAdapter(delay=0))
    with TestClient(app2, base_url="http://127.0.0.1:8000") as org2:
        signup(org2, "org2@b.vn", "Long2")
        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=60)
        p_no = org2.post(f"{A}/meeting-plans", json={"title": "No Meet", "starts_at": s1, "ends_at": e1}).json()
        assert p_no["meet_state"] == "none"
        r_503 = org2.post(f"{A}/meeting-plans/{p_no['plan_id']}/meet-link")
        assert r_503.status_code == 503 and r_503.json()["error"]["code"] == "meet_failed"
        assert org2.get(f"{A}/meeting-plans/{p_no['plan_id']}").json()["meet_state"] == "none"

        # Manual pasted link -> manual; clearing -> none
        p_man = org2.post(
            f"{A}/meeting-plans",
            json={"title": "Manual", "starts_at": s1, "ends_at": e1, "meet_url": "https://meet.google.com/man-ual-123"},
        ).json()
        assert p_man["meet_state"] == "manual" and p_man["meet_error"] is None
        p_clr = org2.patch(f"{A}/meeting-plans/{p_man['plan_id']}", json={"meet_url": None}).json()
        assert p_clr["meet_url"] is None and p_clr["meet_state"] == "none" and p_clr["meet_error"] is None


def test_second_edit_keeps_mails_the_first_one_still_owes(settings):
    """Two edits before the mailer runs: the pending "changed" and "removed" mails must survive the second one."""
    app = create_app(_cfg_on(settings), FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        vy_u, an_u, han_u = (signup(new_client(app), f"{n}@b.vn", n) for n in ("Vy", "An", "Han"))
        ids = [u["user_id"] for u in (vy_u, an_u, han_u)]
        s1, e1 = _future_slot(hours_ahead=48)
        s2, e2 = _future_slot(hours_ahead=72)
        url = f"{A}/meeting-plans/" + str(org.post(f"{A}/meeting-plans", json={
            "title": "Demo", "starts_at": s1, "ends_at": e1, "attendee_ids": ids[:2]}).json()["plan_id"])
        with app.state.db.session() as s:  # everybody already got the invitation
            for row in s.execute(select(m.EmailOutbox).where(m.EmailOutbox.subject.contains("Lời mời họp"))).scalars():
                row.sent_at = m.now_iso()

        assert org.patch(url, json={"starts_at": s2, "ends_at": e2, "attendee_ids": ids[:1]}).status_code == 200
        assert org.patch(url, json={"attendee_ids": [ids[0], ids[2]]}).status_code == 200

        pending = [(r.user_id, r.subject.split("] ")[1].split(":")[0]) for r in _outbox(app)
                   if r.sent_at is None and "Sắp họp" not in r.subject]
        assert sorted(pending) == sorted([
            (org_u["user_id"], "Lịch họp thay đổi"), (ids[0], "Lịch họp thay đổi"),
            (ids[1], "Bạn không còn trong lịch họp"), (ids[2], "Lời mời họp")])


def test_changes_are_saved_before_the_response(settings, monkeypatch):
    """The UI refetches right after a change: another connection must already see it when the answer is built."""
    app = create_app(_cfg_on(settings, meet_on=True), FakeAdapter(delay=0))
    db_path = settings.data_dir / "meetingone.db"
    original, seen = plans.serialize.meeting_plan, []

    def spy(plan, me):
        conn = sqlite3.connect(db_path)
        seen.append(conn.execute("SELECT title, status, meet_url FROM meeting_plans WHERE plan_id = ?",
                                 (plan.plan_id,)).fetchone())
        conn.close()
        return original(plan, me)

    monkeypatch.setattr(plans.serialize, "meeting_plan", spy)
    monkeypatch.setattr(meet, "create_link", lambda _cfg: "https://meet.google.com/aaa-bbbb-ccc")
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        signup(org, "org@b.vn", "Long")
        s1, e1 = _future_slot()
        url = f"{A}/meeting-plans/" + str(org.post(f"{A}/meeting-plans", json={
            "title": "A", "starts_at": s1, "ends_at": e1}).json()["plan_id"])
        org.patch(url, json={"title": "B", "meet_url": None})
        org.post(f"{url}/meet-link")
        org.post(f"{url}/cancel")
    link = "https://meet.google.com/aaa-bbbb-ccc"
    assert seen == [("A", "planned", link), ("B", "planned", None), ("B", "planned", link), ("B", "cancelled", link)]


def test_list_default_hides_past_and_cancelled(settings):
    app = create_app(_cfg_on(settings, mail_on=False), FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        signup(org, "org@b.vn", "Long")
        s_fut, e_fut = _future_slot(hours_ahead=24, duration_minutes=60)
        p_fut = org.post(f"{A}/meeting-plans", json={"title": "Upcoming", "starts_at": s_fut, "ends_at": e_fut}).json()
        p_can = org.post(f"{A}/meeting-plans", json={"title": "Cancelled", "starts_at": s_fut, "ends_at": e_fut}).json()
        assert org.post(f"{A}/meeting-plans/{p_can['plan_id']}/cancel").status_code == 200
        p_past = org.post(f"{A}/meeting-plans", json={"title": "Past", "starts_at": s_fut, "ends_at": e_fut}).json()

        past_start = (dt.datetime.now(VN) - dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        past_end = (dt.datetime.now(VN) - dt.timedelta(days=2) + dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        with app.state.db.session() as s:
            row = s.get(m.MeetingPlan, p_past["plan_id"])
            row.starts_at = past_start
            row.ends_at = past_end

        # Default: hides past and cancelled
        assert [x["plan_id"] for x in org.get(f"{A}/meeting-plans").json()["items"]] == [p_fut["plan_id"]]
        # Explicit from in the past shows the past one
        from_past = (dt.datetime.now(VN) - dt.timedelta(days=3)).strftime("%Y-%m-%d")
        assert [x["plan_id"] for x in org.get(f"{A}/meeting-plans", params={"from": from_past}).json()["items"]] == [
            p_past["plan_id"],
            p_fut["plan_id"],
        ]
        # include_cancelled=true shows the cancelled one
        assert [x["plan_id"] for x in org.get(f"{A}/meeting-plans", params={"include_cancelled": "true"}).json()["items"]] == [
            p_fut["plan_id"],
            p_can["plan_id"],
        ]


def test_failed_invite_at_max_attempts_gets_new_invite_on_edit(settings):
    app = create_app(_cfg_on(settings, mail_on=True), FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        vy_u = signup(new_client(app), "vy@b.vn", "Vy")
        han_u = signup(new_client(app), "han@b.vn", "Hân")
        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=60)
        plan = org.post(
            f"{A}/meeting-plans",
            json={"title": "Retry Invite", "starts_at": s1, "ends_at": e1, "attendee_ids": [vy_u["user_id"]]},
        ).json()
        pid = plan["plan_id"]

        with app.state.db.session() as s:
            for row in s.execute(select(m.EmailOutbox).where(m.EmailOutbox.plan_id == pid, m.EmailOutbox.kind == "invite")).scalars():
                if row.user_id == org_u["user_id"]:
                    row.sent_at = mail._iso(dt.datetime.now(dt.timezone.utc))
                else:
                    row.attempts = mail.MAX_ATTEMPTS
                    row.last_error = "SMTPRecipientsRefused (550)"

        assert org.patch(
            f"{A}/meeting-plans/{pid}",
            json={"attendee_ids": [vy_u["user_id"], han_u["user_id"]]},
        ).status_code == 200

        vy_invites = [r for r in _outbox(app) if r.plan_id == pid and r.user_id == vy_u["user_id"] and r.kind == "invite"]
        assert len(vy_invites) == 1
        assert vy_invites[0].attempts == 0
        assert vy_invites[0].sent_at is None


def test_bell_notifications_all_kinds_and_mail_off(settings, monkeypatch):
    app = create_app(_cfg_on(settings, mail_on=False, meet_on=True), FakeAdapter(delay=0))
    monkeypatch.setattr(meet, "create_link", lambda _cfg: "https://meet.google.com/bell-test-123")
    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        vy_c = new_client(app)
        vy_u = signup(vy_c, "vy@b.vn", "Vy")
        han_c = new_client(app)
        han_u = signup(han_c, "han@b.vn", "Hân")
        an_c = new_client(app)
        an_u = signup(an_c, "an@b.vn", "An")
        proj = org.post(f"{A}/projects", json={"name": "BellProj"}).json()

        notes = lambda c: c.get(f"{A}/me/notifications").json()["items"]  # noqa: E731

        # 1) Create without Meet link (fail) -> attendees get meeting_planned, organizer gets nothing
        monkeypatch.setattr(meet, "create_link", lambda _cfg: (_ for _ in ()).throw(meet.MeetError("down")))
        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=60)
        plan = org.post(
            f"{A}/meeting-plans",
            json={"title": "Bell Mtg", "starts_at": s1, "ends_at": e1, "attendee_ids": [vy_u["user_id"], han_u["user_id"]]},
        ).json()
        pid = plan["plan_id"]
        assert notes(org) == []
        for c in (vy_c, han_c):
            items = notes(c)
            assert len(items) == 1
            assert items[0]["kind"] == "meeting_planned"
            assert items[0]["params"] == {"title": "Bell Mtg", "starts_at": s1, "by": org_u["display_name"]}
            assert items[0]["href"] == f"/plans/{pid}"

        # 2) Project-only change -> no bell notification
        assert org.patch(f"{A}/meeting-plans/{pid}", json={"project_id": proj["project_id"]}).status_code == 200
        assert len(notes(vy_c)) == 1 and len(notes(han_c)) == 1

        # 3) Attendees-only change (add An, remove Hân, keep Vy) -> only An gets meeting_planned
        assert org.patch(
            f"{A}/meeting-plans/{pid}",
            json={"attendee_ids": [vy_u["user_id"], an_u["user_id"]]},
        ).status_code == 200
        assert len(notes(vy_c)) == 1
        assert len(notes(han_c)) == 1
        assert [n["kind"] for n in notes(an_c)] == ["meeting_planned"]
        assert notes(org) == []

        # 4) Content change (title) -> kept attendees (Vy, An) get meeting_plan_changed
        assert org.patch(f"{A}/meeting-plans/{pid}", json={"title": "Bell Mtg 2"}).status_code == 200
        assert [n["kind"] for n in notes(vy_c)] == ["meeting_plan_changed", "meeting_planned"]
        assert notes(vy_c)[0]["params"] == {"title": "Bell Mtg 2", "starts_at": s1, "by": org_u["display_name"]}
        assert [n["kind"] for n in notes(an_c)] == ["meeting_plan_changed", "meeting_planned"]
        assert len(notes(han_c)) == 1
        assert notes(org) == []

        # 5) /meet-link success -> kept attendees get meeting_plan_changed
        monkeypatch.setattr(meet, "create_link", lambda _cfg: "https://meet.google.com/bell-test-123")
        assert org.post(f"{A}/meeting-plans/{pid}/meet-link").status_code == 200
        assert [n["kind"] for n in notes(vy_c)] == ["meeting_plan_changed", "meeting_plan_changed", "meeting_planned"]
        assert [n["kind"] for n in notes(an_c)] == ["meeting_plan_changed", "meeting_plan_changed", "meeting_planned"]
        assert notes(org) == []

        # 6) Cancel -> attendees get meeting_plan_cancelled
        assert org.post(f"{A}/meeting-plans/{pid}/cancel").status_code == 200
        assert notes(vy_c)[0]["kind"] == "meeting_plan_cancelled"
        assert notes(vy_c)[0]["params"] == {"title": "Bell Mtg 2", "by": org_u["display_name"]}
        assert notes(vy_c)[0]["href"] == f"/plans/{pid}"
        assert notes(an_c)[0]["kind"] == "meeting_plan_cancelled"
        assert notes(org) == []


def test_upload_with_plan_id_defaults_permissions_race_and_delete(settings, monkeypatch):
    cfg = _cfg_on(settings, mail_on=False, private_directory=True)
    app = create_app(cfg, FakeAdapter(delay=0))
    db_path = cfg.data_dir / "meetingone.db"

    def _upload(client, data):
        return client.post(
            f"{A}/meetings",
            files={"file": ("rec.wav", wav_bytes(2), "audio/wav")},
            data=data,
        )

    def _move_to_past(plan_id: int) -> None:
        past_s = (dt.datetime.now(VN) - dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
        past_e = (dt.datetime.now(VN) + dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
        with app.state.db.session() as s:
            row = s.get(m.MeetingPlan, plan_id)
            row.starts_at = past_s
            row.ends_at = past_e

    with TestClient(app, base_url="http://127.0.0.1:8000") as org:
        org_u = signup(org, "org@b.vn", "Long")
        vy_c = new_client(app)
        vy_u = signup(vy_c, "vy@b.vn", "Vy")
        mem_c = new_client(app)
        mem_u = signup(mem_c, "mem@b.vn", "Hân")
        stranger_c = new_client(app)
        signup(stranger_c, "str@b.vn", "An")

        # Introduce vy_u and mem_u to org via exact email, leave vy_u un-introduced to mem/others;
        # also create a plan where org only knows vy_u via project or plan, and test private_directory.
        assert org.get(f"{A}/users", params={"q": "vy@b.vn"}).status_code == 200
        assert org.get(f"{A}/users", params={"q": "mem@b.vn"}).status_code == 200
        proj = org.post(f"{A}/projects", json={"name": "P1", "member_ids": [vy_u["user_id"], mem_u["user_id"]]}).json()
        proj2 = org.post(f"{A}/projects", json={"name": "P2", "member_ids": [vy_u["user_id"]]}).json()

        # Project owned by vy_u where org is only a member
        assert vy_c.get(f"{A}/users", params={"q": "org@b.vn"}).status_code == 200
        proj_vy = vy_c.post(f"{A}/projects", json={"name": "VyProj", "member_ids": [org_u["user_id"]]}).json()

        s1, e1 = _future_slot(hours_ahead=48, duration_minutes=60)
        p_main = org.post(
            f"{A}/meeting-plans",
            json={"title": "Kế hoạch 1", "project_id": proj["project_id"], "starts_at": s1, "ends_at": e1,
                  "attendee_ids": [vy_u["user_id"]]},
        ).json()
        pid = p_main["plan_id"]

        # Not started yet -> 409
        assert _upload(org, {"plan_id": str(pid)}).status_code == 409

        # Stranger or unknown plan -> 422 field plan_id
        r_unk = _upload(org, {"plan_id": "99999"})
        assert r_unk.status_code == 422 and r_unk.json()["error"]["details"]["field"] == "plan_id"
        r_str = _upload(stranger_c, {"plan_id": str(pid)})
        assert r_str.status_code == 422 and r_str.json()["error"]["details"]["field"] == "plan_id"

        _move_to_past(pid)

        # Project member who is not an attendee -> 403
        assert _upload(mem_c, {"plan_id": str(pid)}).status_code == 403

        # Attendee uploads without title/participants/project -> fills from plan, even with private_directory
        r_ok = _upload(vy_c, {"plan_id": str(pid)})
        assert r_ok.status_code == 202, r_ok.text
        mt1 = r_ok.json()
        assert mt1["title"] == "Kế hoạch 1"
        assert mt1["project"]["project_id"] == proj["project_id"]
        assert {p["user_id"] for p in mt1["participants"]} == {org_u["user_id"], vy_u["user_id"]}
        assert org.get(f"{A}/meeting-plans/{pid}").json()["meeting_id"] == mt1["meeting_id"]

        # Second upload for same plan -> 409
        assert _upload(org, {"plan_id": str(pid)}).status_code == 409

        # Deleting the meeting frees the plan; then client values win on re-upload
        app.state.jobs.wait_idle()
        assert vy_c.delete(f"{A}/meetings/{mt1['meeting_id']}").status_code == 204
        assert org.get(f"{A}/meeting-plans/{pid}").json()["meeting_id"] is None

        r_win = _upload(
            org,
            {
                "plan_id": str(pid),
                "title": "Tiêu đề riêng",
                "participant_ids": str(org_u["user_id"]),
                "project_id": str(proj2["project_id"]),
            },
        )
        assert r_win.status_code == 202, r_win.text
        mt2 = r_win.json()
        assert mt2["title"] == "Tiêu đề riêng"
        assert mt2["project"]["project_id"] == proj2["project_id"]
        assert {p["user_id"] for p in mt2["participants"]} == {org_u["user_id"]}
        app.state.jobs.wait_idle()

        # Cancelled plan -> 409 (even after start time)
        p_can = org.post(f"{A}/meeting-plans", json={"title": "Sẽ huỷ", "starts_at": s1, "ends_at": e1}).json()
        assert org.post(f"{A}/meeting-plans/{p_can['plan_id']}/cancel").status_code == 200
        _move_to_past(p_can["plan_id"])
        assert _upload(org, {"plan_id": str(p_can["plan_id"])}).status_code == 409

        # Plan whose project owner is not attending -> saved without project (no 403),
        # while explicit project_id still gives 403
        p_no_owner = org.post(
            f"{A}/meeting-plans",
            json={"title": "Không có chủ project", "project_id": proj_vy["project_id"], "starts_at": s1, "ends_at": e1},
        ).json()
        _move_to_past(p_no_owner["plan_id"])
        assert _upload(org, {"plan_id": str(p_no_owner["plan_id"]), "project_id": str(proj_vy["project_id"])}).status_code == 403
        r_no_proj = _upload(org, {"plan_id": str(p_no_owner["plan_id"])})
        assert r_no_proj.status_code == 202, r_no_proj.text
        assert r_no_proj.json()["project"] is None
        app.state.jobs.wait_idle()

        # Race: plan gets linked between initial check and DB insert -> 409, no folder left, no job submitted
        p_race = org.post(f"{A}/meeting-plans", json={"title": "Race Upload", "starts_at": s1, "ends_at": e1}).json()
        _move_to_past(p_race["plan_id"])
        folders_before = set((cfg.data_dir / "meetings").iterdir()) if (cfg.data_dir / "meetings").exists() else set()
        submitted: list[str] = []
        orig_submit = app.state.jobs.submit
        monkeypatch.setattr(app.state.jobs, "submit", lambda mid, *a, **kw: submitted.append(mid))
        orig_save = storage.save_upload

        def race_save(upload_file, dst, max_mb):
            res = orig_save(upload_file, dst, max_mb)
            conn = sqlite3.connect(db_path, timeout=0.5)
            try:
                conn.execute(
                    "INSERT INTO meetings (meeting_id, meeting_date, audio_path) VALUES ('mtg_race_win', '2026-12-20', 'x.wav')"
                )
                conn.execute(
                    "UPDATE meeting_plans SET meeting_id = 'mtg_race_win' WHERE plan_id = ?",
                    (p_race["plan_id"],),
                )
                conn.commit()
            finally:
                conn.close()
            return res

        monkeypatch.setattr(storage, "save_upload", race_save)
        r_race = _upload(org, {"plan_id": str(p_race["plan_id"])})
        assert r_race.status_code == 409
        folders_after = set((cfg.data_dir / "meetings").iterdir()) if (cfg.data_dir / "meetings").exists() else set()
        assert folders_after == folders_before
        assert submitted == []
        monkeypatch.setattr(app.state.jobs, "submit", orig_submit)
