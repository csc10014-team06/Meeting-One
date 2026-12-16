"""Generic SMTP outbox queue (D20): settings, repr, render, enqueue, Mailer, admin mail-test, lifespan."""
from __future__ import annotations

import datetime as dt
import io
import smtplib
from dataclasses import replace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend import admin
from backend.app import create_app
from backend.db import models as m
from backend.db.session import upgrade
from backend.services import mail
from backend.services.mail import Mailer
from backend.services.pipeline_adapter import FakeAdapter
from backend.settings import Settings

A = "/api/v1"
VN = ZoneInfo("Asia/Ho_Chi_Minh")


class FakeSMTP:
    def __init__(self, fail_for: dict[str, Exception] | None = None, drop_for: set[str] | None = None):
        self.sent: list = []
        self.fail_for = fail_for or {}
        self.drop_for = drop_for or set()
        self.rset_calls = 0
        self.closed = False

    def send_message(self, msg):
        to = str(msg["To"])
        if to in self.drop_for:
            raise smtplib.SMTPServerDisconnected("connection dropped")
        if to in self.fail_for:
            raise self.fail_for[to]
        self.sent.append(msg)

    def rset(self):
        self.rset_calls += 1

    def quit(self):
        self.closed = True


def _mail_settings(settings: Settings, **overrides) -> Settings:
    base = dict(
        smtp_host="smtp.example.net",
        smtp_port=587,
        smtp_user="bot@meetingone.vn",
        smtp_password="super-secret-password",
        mail_from="noreply@meetingone.vn",
        mail_from_name="MeetingOne",
        app_url="https://app.meetingone.vn",
    )
    base.update(overrides)
    return replace(settings, **base)


def _outbox(app) -> list[m.EmailOutbox]:
    with app.state.db.session() as s:
        return list(s.execute(select(m.EmailOutbox).order_by(m.EmailOutbox.email_id)).scalars())


def _html_body(msg) -> str:
    part = msg.get_body(preferencelist=("html",))
    return part.get_content() if part else ""


def _text_body(msg) -> str:
    part = msg.get_body(preferencelist=("plain",))
    return part.get_content() if part else ""


def test_settings_mail_meet_and_repr(tmp_path, monkeypatch):
    s_off = Settings.from_env(tmp_path / "missing.env")
    assert s_off.mail_on is False
    assert s_off.meet_on is False
    assert s_off.smtp_port == 587
    assert s_off.mail_from_name == "MeetingOne"
    assert s_off.app_url == "http://localhost:8000"

    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    with pytest.raises(ValueError):
        Settings.from_env(tmp_path / "missing.env")

    monkeypatch.setenv("SMTP_USER", "bot@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "my-secret-pw")
    monkeypatch.setenv("SHARE_URL", "https://mo.trycloudflare.com/")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid-123")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csec-super-secret")
    monkeypatch.setenv("GOOGLE_REFRESH_TOKEN", "rtok-super-secret")
    s_on = Settings.from_env(tmp_path / "missing.env")
    assert s_on.mail_on is True
    assert s_on.meet_on is True
    assert s_on.mail_from == "bot@gmail.com"
    assert s_on.app_url == "https://mo.trycloudflare.com"
    rep = repr(s_on)
    assert "my-secret-pw" not in rep
    assert "csec-super-secret" not in rep
    assert "rtok-super-secret" not in rep

    monkeypatch.setenv("APP_URL", "https://custom.vn///")
    monkeypatch.setenv("MAIL_FROM", "custom@meetingone.vn")
    monkeypatch.delenv("GOOGLE_REFRESH_TOKEN")
    s2 = Settings.from_env(tmp_path / "missing.env")
    assert s2.app_url == "https://custom.vn"
    assert s2.mail_from == "custom@meetingone.vn"
    assert s2.meet_on is False


def test_render_escaping_and_newlines():
    subj = mail.subject_line("  Họp\n  tuần   1  ")
    assert subj == "[MeetingOne] Họp tuần 1"

    text, body_html = mail.render(
        'Vy <"test">',
        "Tiêu đề & <tag>",
        "Giới thiệu 'quote'",
        [("Cuộc họp", "A & B"), ("Nội dung", "Dòng 1\n<script>alert(1)</script>")],
        ("Vào họp", 'https://meet.google.com/abc?a="1"'),
    )
    assert "Chào Vy <\"test\">," in text
    assert "Nội dung: Dòng 1\n<script>alert(1)</script>" in text
    assert "<script>" not in body_html
    assert "Dòng 1<br>&lt;script&gt;alert(1)&lt;/script&gt;" in body_html
    assert "&#x27;quote&#x27;" in body_html
    assert "&quot;1&quot;" in body_html
    assert mail.FOOTER in body_html


def test_future_send_at_waits_until_due(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))
    fake = FakeSMTP()
    monkeypatch.setattr(Mailer, "_connect", lambda self: fake)

    t0 = dt.datetime(2028, 6, 1, 8, 0, tzinfo=dt.timezone.utc)
    due = t0 + dt.timedelta(minutes=30)

    with app.state.db.session() as s:
        u = m.User(email="vy@b.vn", password_hash="h", full_name="Vy", display_name="Vy")
        s.add(u)
        s.flush()
        text, body_html = mail.render(u.display_name, "Nhắc", "Sắp họp", [("Cuộc họp", "Test")], ("Mở", cfg.app_url))
        mail.enqueue(
            s,
            u.user_id,
            "reminder",
            mail.subject_line("Nhắc họp"),
            text,
            body_html,
            send_at=mail._iso(due),
            expires_at=mail._iso(due + dt.timedelta(hours=1)),
        )

    mailer = Mailer(app.state.db, cfg)
    mailer.tick(due - dt.timedelta(seconds=1))
    assert fake.sent == []

    mailer.tick(due)
    assert len(fake.sent) == 1
    assert fake.sent[0]["To"] == "vy@b.vn"
    assert _outbox(app)[0].sent_at is not None


def test_retry_pause_expiry_and_reserved_domains(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))

    with app.state.db.session() as s:
        u_ok = m.User(email="ok@b.vn", password_hash="h", full_name="Ok", display_name="Ok")
        u_bad = m.User(email="bad@b.vn", password_hash="h", full_name="Bad", display_name="Bad")
        u_test = m.User(email="long@meetingone.test", password_hash="h", full_name="Test", display_name="Test")
        s.add_all([u_ok, u_bad, u_test])
        s.flush()
        t0 = dt.datetime(2028, 1, 12, 1, 0, tzinfo=dt.timezone.utc)
        t0_iso = mail._iso(t0)
        s.add_all([
            m.EmailOutbox(user_id=u_test.user_id, kind="test", subject="[MeetingOne] T", body_text="t", body_html="<p>t</p>",
                          created_at=t0_iso, next_try_at=t0_iso),
            m.EmailOutbox(user_id=u_bad.user_id, kind="test", subject="[MeetingOne] B", body_text="b", body_html="<p>b</p>",
                          created_at=t0_iso, next_try_at=t0_iso),
            m.EmailOutbox(user_id=u_ok.user_id, kind="test", subject="[MeetingOne] O", body_text="o", body_html="<p>o</p>",
                          created_at=t0_iso, next_try_at=t0_iso),
            m.EmailOutbox(user_id=u_ok.user_id, kind="test", subject="[MeetingOne] Expired", body_text="e", body_html="<p>e</p>",
                          created_at=t0_iso, next_try_at=t0_iso, expires_at=mail._iso(t0 - dt.timedelta(minutes=1))),
        ])

    # 1) Login failure -> no attempts counted, paused for 5 minutes
    connects = 0

    def fail_connect(self):
        nonlocal connects
        connects += 1
        raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Authentication failed")

    monkeypatch.setattr(Mailer, "_connect", fail_connect)
    mailer = Mailer(app.state.db, cfg)
    mailer.tick(t0)
    assert connects == 1
    rows = {r.subject: r for r in _outbox(app)}
    assert rows["[MeetingOne] T"].attempts == 5 and rows["[MeetingOne] T"].last_error == "reserved domain"
    assert rows["[MeetingOne] B"].attempts == 0 and rows["[MeetingOne] O"].attempts == 0

    mailer.tick(t0 + dt.timedelta(minutes=4, seconds=59))
    assert connects == 1

    # 2) After 5 minutes: one refused recipient does NOT stop the other; expired row not sent
    fake = FakeSMTP(fail_for={"bad@b.vn": smtplib.SMTPRecipientsRefused({"bad@b.vn": (550, b"No such user")})})
    monkeypatch.setattr(Mailer, "_connect", lambda self: fake)
    t1 = t0 + dt.timedelta(minutes=5)
    mailer.tick(t1)
    assert fake.rset_calls == 1
    assert [str(msg["To"]) for msg in fake.sent] == ["ok@b.vn"]

    rows = {r.subject: r for r in _outbox(app)}
    assert rows["[MeetingOne] O"].sent_at is not None
    assert rows["[MeetingOne] B"].attempts == 1
    assert rows["[MeetingOne] B"].last_error == "SMTPRecipientsRefused (550)"
    assert "bad@b.vn" not in rows["[MeetingOne] B"].last_error
    assert rows["[MeetingOne] B"].next_try_at > mail._iso(t1)
    assert rows["[MeetingOne] Expired"].sent_at is None

    # 3) Connection dropping mid-send -> counts an attempt + back-off, pauses for 5 minutes
    with app.state.db.session() as s:
        u_ok2 = s.execute(select(m.User).where(m.User.email == "ok@b.vn")).scalar_one()
        t2 = t1 + dt.timedelta(minutes=1)
        t2_iso = mail._iso(t2)
        s.add(m.EmailOutbox(user_id=u_ok2.user_id, kind="test", subject="[MeetingOne] Drop", body_text="d", body_html="<p>d</p>",
                            created_at=t2_iso, next_try_at=t2_iso))
    drop_connects = 0

    def drop_connect(self):
        nonlocal drop_connects
        drop_connects += 1
        return FakeSMTP(drop_for={"ok@b.vn"})

    monkeypatch.setattr(Mailer, "_connect", drop_connect)
    mailer.tick(t2)
    assert drop_connects == 1
    drop_row = {r.subject: r for r in _outbox(app)}["[MeetingOne] Drop"]
    assert drop_row.attempts == 1
    assert drop_row.last_error == "SMTPServerDisconnected"
    assert drop_row.next_try_at == mail._iso(t2 + dt.timedelta(minutes=10))
    assert drop_row.sent_at is None
    mailer.tick(t2 + dt.timedelta(minutes=2))
    assert drop_connects == 1


def test_drop_reaches_max_attempts_and_purges_old_sent(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))

    t0 = dt.datetime(2028, 3, 1, 8, 0, tzinfo=dt.timezone.utc)
    t0_iso = mail._iso(t0)
    with app.state.db.session() as s:
        u_drop = m.User(email="drop@b.vn", password_hash="h", full_name="Drop", display_name="Drop")
        u_ok = m.User(email="ok@b.vn", password_hash="h", full_name="Ok", display_name="Ok")
        s.add_all([u_drop, u_ok])
        s.flush()
        s.add_all([
            m.EmailOutbox(user_id=u_drop.user_id, kind="invite", subject="[MeetingOne] AlwaysDrop", body_text="d",
                          body_html="<p>d</p>", created_at=t0_iso, next_try_at=t0_iso),
            m.EmailOutbox(user_id=u_ok.user_id, kind="invite", subject="[MeetingOne] NextRow", body_text="o",
                          body_html="<p>o</p>", created_at=t0_iso, next_try_at=t0_iso),
            m.EmailOutbox(user_id=u_ok.user_id, kind="test", subject="[MeetingOne] OldSent", body_text="x",
                          body_html="<p>x</p>", created_at=t0_iso, next_try_at=t0_iso,
                          sent_at=mail._iso(t0 - dt.timedelta(days=31))),
            m.EmailOutbox(user_id=u_ok.user_id, kind="test", subject="[MeetingOne] RecentSent", body_text="y",
                          body_html="<p>y</p>", created_at=t0_iso, next_try_at=t0_iso,
                          sent_at=mail._iso(t0 - dt.timedelta(days=29))),
        ])

    sent_msgs: list = []

    def make_smtp(self):
        smtp = FakeSMTP(drop_for={"drop@b.vn"})
        smtp.sent = sent_msgs
        return smtp

    monkeypatch.setattr(Mailer, "_connect", make_smtp)
    mailer = Mailer(app.state.db, cfg)

    cur = t0
    for attempt in range(1, mail.MAX_ATTEMPTS + 1):
        mailer.tick(cur)
        cur += dt.timedelta(minutes=5 * (2 ** attempt))

    rows = {r.subject: r for r in _outbox(app)}
    assert "[MeetingOne] OldSent" not in rows
    assert "[MeetingOne] RecentSent" in rows
    assert rows["[MeetingOne] AlwaysDrop"].attempts == mail.MAX_ATTEMPTS
    assert rows["[MeetingOne] NextRow"].sent_at is None

    # Next tick after pause: AlwaysDrop (attempts=5) no longer blocks NextRow; OldSent already purged even before pause
    mailer.tick(cur)
    assert [str(msg["To"]) for msg in sent_msgs] == ["ok@b.vn"]
    rows = {r.subject: r for r in _outbox(app)}
    assert rows["[MeetingOne] NextRow"].sent_at is not None

    # Purge also runs even while mailer is paused
    now2 = cur + dt.timedelta(days=31)
    mailer._paused_until = now2 + dt.timedelta(minutes=5)
    mailer.tick(now2)
    rows = {r.subject: r for r in _outbox(app)}
    assert "[MeetingOne] RecentSent" not in rows
    assert "[MeetingOne] NextRow" not in rows
    assert "[MeetingOne] AlwaysDrop" in rows  # unsent kept


def _plan_with_rows(app, t0: dt.datetime, kinds: list[tuple[str, str]], **row_extra):
    """An organizer, one plan and one outbox row per (email, subject); returns (organizer_id, plan_id)."""
    t0_iso = mail._iso(t0)
    with app.state.db.session() as s:
        org = m.User(email="long@b.vn", password_hash="h", full_name="Long", display_name="Long")
        s.add(org)
        s.flush()
        plan = m.MeetingPlan(title="Họp tuần 4", organizer_user_id=org.user_id, starts_at="2028-06-01T14:00",
                             ends_at="2028-06-01T15:00")
        s.add(plan)
        s.flush()
        for email_addr, subject in kinds:
            u = s.execute(select(m.User).where(m.User.email == email_addr)).scalar_one_or_none()
            if u is None:
                u = m.User(email=email_addr, password_hash="h", full_name=email_addr, display_name=email_addr[:3])
                s.add(u)
                s.flush()
            s.add(m.EmailOutbox(user_id=u.user_id, plan_id=plan.plan_id, kind="invite", subject=subject,
                                body_text="x", body_html="<p>x</p>", created_at=t0_iso, next_try_at=t0_iso,
                                **row_extra))
        return org.user_id, plan.plan_id


def _bells(app, user_id: int) -> list[m.Notification]:
    with app.state.db.session() as s:
        return list(s.execute(select(m.Notification).where(m.Notification.user_id == user_id)).scalars())


def test_one_unbuildable_email_does_not_block_the_queue(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))
    t0 = dt.datetime(2028, 5, 1, 8, 0, tzinfo=dt.timezone.utc)
    org_id, _ = _plan_with_rows(app, t0, [("bad@b.vn", "[MeetingOne] Bad"), ("ok@b.vn", "[MeetingOne] Ok")])
    fake = FakeSMTP(fail_for={"bad@b.vn": UnicodeEncodeError("ascii", "đ", 0, 1, "not ascii")})
    monkeypatch.setattr(Mailer, "_connect", lambda self: fake)

    mailer = Mailer(app.state.db, cfg)
    mailer.tick(t0)
    assert [str(msg["To"]) for msg in fake.sent] == ["ok@b.vn"]  # the row after the bad one still goes out
    rows = {r.subject: r for r in _outbox(app)}
    assert rows["[MeetingOne] Bad"].attempts == 1
    assert rows["[MeetingOne] Bad"].sent_at is None
    assert _bells(app, org_id) == []  # not given up yet

    # After MAX_ATTEMPTS the organizer is told with the bell
    cur = t0
    for attempt in range(1, mail.MAX_ATTEMPTS):
        cur += dt.timedelta(minutes=5 * (2 ** attempt))
        mailer.tick(cur)
    assert {r.subject: r for r in _outbox(app)}["[MeetingOne] Bad"].attempts == mail.MAX_ATTEMPTS
    bells = _bells(app, org_id)
    assert [b.kind for b in bells] == ["meeting_mail_failed"]
    assert "Họp tuần 4" in bells[0].params and "bad" in bells[0].params


def test_expired_unsent_email_tells_the_organizer(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))
    t0 = dt.datetime(2028, 5, 1, 8, 0, tzinfo=dt.timezone.utc)
    org_id, plan_id = _plan_with_rows(app, t0, [("vy@b.vn", "[MeetingOne] Late")],
                                      expires_at=mail._iso(t0 + dt.timedelta(minutes=10)))
    monkeypatch.setattr(Mailer, "_connect", lambda self: (_ for _ in ()).throw(OSError("smtp down")))

    mailer = Mailer(app.state.db, cfg)
    mailer.tick(t0)  # SMTP down: paused, nothing counted
    assert _bells(app, org_id) == []
    mailer.tick(t0 + dt.timedelta(minutes=11))  # still paused, but the row expired meanwhile
    row = _outbox(app)[0]
    assert row.sent_at is None and row.attempts == mail.MAX_ATTEMPTS and row.last_error == mail.EXPIRED_ERROR
    bells = _bells(app, org_id)
    assert [b.kind for b in bells] == ["meeting_mail_failed"] and bells[0].href == f"/plans/{plan_id}"
    mailer.tick(t0 + dt.timedelta(minutes=20))
    assert len(_bells(app, org_id)) == 1  # told once


def test_row_dropped_or_plan_cancelled_after_batch_read_is_not_sent(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))
    t0 = dt.datetime(2028, 5, 1, 8, 0, tzinfo=dt.timezone.utc)
    _, plan_id = _plan_with_rows(app, t0, [("vy@b.vn", "[MeetingOne] Invite")])
    fake = FakeSMTP()

    def slow_connect(self):  # the organizer cancels while the mailer connects
        with app.state.db.session() as s:
            s.get(m.MeetingPlan, plan_id).status = "cancelled"
            s.add(m.EmailOutbox(user_id=s.execute(select(m.User.user_id).where(m.User.email == "vy@b.vn"))
                                .scalar_one(), plan_id=plan_id, kind="cancelled", subject="[MeetingOne] Cancelled",
                                body_text="c", body_html="<p>c</p>", created_at=mail._iso(t0),
                                next_try_at=mail._iso(t0)))
        return fake

    monkeypatch.setattr(Mailer, "_connect", slow_connect)
    Mailer(app.state.db, cfg).tick(t0)
    assert fake.sent == []  # the invite read before the cancel is not sent
    monkeypatch.setattr(Mailer, "_connect", lambda self: fake)
    Mailer(app.state.db, cfg).tick(t0)
    assert [str(msg["Subject"]) for msg in fake.sent] == ["[MeetingOne] Cancelled"]


def test_reserved_domains_never_open_smtp(settings, monkeypatch):
    monkeypatch.setattr(Mailer, "start", lambda self: None)
    cfg = _mail_settings(settings)
    upgrade(cfg.db_url)
    app = create_app(cfg, FakeAdapter(delay=0))
    called = False

    def should_not_connect(self):
        nonlocal called
        called = True
        return FakeSMTP()

    monkeypatch.setattr(Mailer, "_connect", should_not_connect)
    with app.state.db.session() as s:
        u = m.User(email="a@example.com", password_hash="h", full_name="A", display_name="A")
        s.add(u)
        s.flush()
        now_s = mail._iso(dt.datetime(2028, 1, 12, 1, 0, tzinfo=dt.timezone.utc))
        s.add(m.EmailOutbox(user_id=u.user_id, kind="test", subject="[MeetingOne] X", body_text="x", body_html="<p>x</p>",
                            created_at=now_s, next_try_at=now_s))
    Mailer(app.state.db, cfg).tick(dt.datetime(2028, 1, 12, 1, 0, tzinfo=dt.timezone.utc))
    assert called is False
    assert _outbox(app)[0].last_error == "reserved domain"


def test_admin_mail_test_and_lifespan(settings, monkeypatch):
    out = io.StringIO()
    assert admin.mail_test(settings, "vy@b.vn", out=out) is False
    assert "empty" in out.getvalue().lower()

    cfg = _mail_settings(settings)
    fake = FakeSMTP()
    monkeypatch.setattr(Mailer, "_connect", lambda self: fake)
    out = io.StringIO()
    assert admin.mail_test(cfg, "vy@b.vn", out=out) is True
    assert out.getvalue().strip() == "sent"
    assert len(fake.sent) == 1 and fake.sent[0]["To"] == "vy@b.vn"
    assert "Cấu hình SMTP của MeetingOne" in _text_body(fake.sent[0])

    # Failure does not leak password
    def bad_connect(self):
        raise smtplib.SMTPAuthenticationError(535, b"bad auth super-secret-password")

    monkeypatch.setattr(Mailer, "_connect", bad_connect)
    out = io.StringIO()
    assert admin.mail_test(cfg, "vy@b.vn", out=out) is False
    assert "super-secret-password" not in out.getvalue()
    assert "SMTPAuthenticationError" in out.getvalue()

    # App lifespan starts & stops mailer cleanly
    monkeypatch.setattr(Mailer, "_connect", lambda self: FakeSMTP())
    app = create_app(cfg, FakeAdapter(delay=0))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        assert c.get(f"{A}/health").status_code == 200
        assert app.state.mailer._thread is not None
    assert not app.state.mailer._thread.is_alive()
