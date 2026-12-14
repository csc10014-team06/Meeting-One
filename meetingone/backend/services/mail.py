"""Generic e-mail queue over SMTP (D20): `render`, `enqueue`, and background `Mailer` thread."""
from __future__ import annotations

import datetime as dt
import html
import logging
import smtplib
import ssl
import threading
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db.session import Database
from ..settings import Settings
from .notify import notify

log = logging.getLogger("meetingone.mail")

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
RESERVED_TLDS = (".test", ".example", ".invalid", ".localhost", ".local")
RESERVED_HOSTS = ("test", "example", "invalid", "localhost", "local", "example.com", "example.net", "example.org")
RESERVED_SECOND_LEVEL = ("example.com", "example.net", "example.org")
FOOTER = "Email tự động từ MeetingOne. Vui lòng không trả lời email này."
BATCH_LIMIT = 50
MAX_ATTEMPTS = 5
PAUSE_SECONDS = 300
TICK_SECONDS = 30
KEEP_SENT_DAYS = 30
EXPIRED_ERROR = "expired before it could be sent"
# Kinds still worth sending after the plan was cancelled (the others are dropped by drop_unsent, but a batch read
# before the cancel must not send them either).
AFTER_CANCEL_KINDS = ("cancelled", "removed")


def _iso(d: dt.datetime) -> str:
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def subject_line(text: str) -> str:
    return " ".join(f"[MeetingOne] {text}".split())[:150]


def _is_reserved_domain(email_addr: str) -> bool:
    if "@" not in email_addr:
        return False
    domain = email_addr.rsplit("@", 1)[-1].strip().lower()
    if not domain:
        return False
    if domain in RESERVED_HOSTS or any(domain.endswith(t) for t in RESERVED_TLDS):
        return True
    return any(domain.endswith("." + h) for h in RESERVED_SECOND_LEVEL)


def safe_error(exc: Exception) -> str:
    """Exception type and SMTP code only; never include passwords, recipients or message bodies."""
    name = type(exc).__name__
    code = getattr(exc, "smtp_code", None)
    if code is None and isinstance(exc, smtplib.SMTPRecipientsRefused) and exc.recipients:
        first = next(iter(exc.recipients.values()), None)
        if isinstance(first, tuple) and first:
            code = first[0]
    return f"{name} ({code})" if code is not None else name


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def render(
    display_name: str,
    heading: str,
    intro: str,
    rows: list[tuple[str, str]],
    button: tuple[str, str],
) -> tuple[str, str]:
    btn_label, btn_url = button
    text_lines = [f"Chào {display_name},", "", heading, intro, ""]
    html_rows: list[str] = []

    for label, value in rows:
        clean_val = value.replace("\r\n", "\n").replace("\r", "\n")
        text_lines.append(f"{label}: {clean_val}")
        val_html = _esc(clean_val).replace("\n", "<br>")
        html_rows.append(
            "<tr>"
            '<td style="padding:5px 0;font-size:13px;color:#6b7280;width:120px;vertical-align:top;">'
            f"{_esc(label)}</td>"
            '<td style="padding:5px 0;font-size:14px;color:#111827;vertical-align:top;">'
            f"{val_html}</td>"
            "</tr>"
        )

    text_lines.extend(["", f"{btn_label}: {btn_url}", "", FOOTER])
    body_text = "\n".join(text_lines)

    rows_table = (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="border:1px solid #e5e7eb;border-radius:8px;background:#f9fafb;">'
        '<tr><td style="padding:10px 14px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        + "".join(html_rows)
        + "</table></td></tr></table>"
        if html_rows
        else ""
    )
    body_html = (
        '<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"></head>'
        '<body style="margin:0;padding:0;background-color:#f3f4f6;'
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#111827;\">"
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="background-color:#f3f4f6;padding:24px 12px;">'
        '<tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'style="max-width:600px;background-color:#ffffff;border-radius:12px;border:1px solid #e5e7eb;">'
        '<tr><td style="padding:28px 28px 24px;">'
        f'<p style="margin:0 0 12px;font-size:15px;color:#374151;">Chào {_esc(display_name)},</p>'
        f'<h1 style="margin:0 0 10px;font-size:19px;font-weight:700;color:#111827;">{_esc(heading)}</h1>'
        f'<p style="margin:0 0 18px;font-size:15px;line-height:1.5;color:#374151;">{_esc(intro)}</p>'
        f"{rows_table}"
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin-top:16px;">'
        '<tr><td style="border-radius:8px;background-color:#2563eb;">'
        f'<a href="{_esc(btn_url)}" style="display:inline-block;padding:11px 20px;font-size:14px;'
        f'font-weight:600;color:#ffffff;text-decoration:none;">{_esc(btn_label)}</a>'
        "</td></tr></table>"
        f'<p style="margin:24px 0 0;font-size:12px;color:#6b7280;">{_esc(FOOTER)}</p>'
        "</td></tr></table>"
        "</td></tr></table></body></html>"
    )
    return body_text, body_html


def enqueue(
    s: Session,
    user_id: int,
    kind: str,
    subject: str,
    body_text: str,
    body_html: str,
    *,
    plan_id: int | None = None,
    send_at: str | None = None,
    expires_at: str | None = None,
) -> None:
    """Add an outbox row inside the caller's transaction (never touches the network)."""
    now = m.now_iso()
    s.add(
        m.EmailOutbox(
            user_id=user_id,
            plan_id=plan_id,
            kind=kind,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            created_at=now,
            next_try_at=send_at or now,
            expires_at=expires_at,
        )
    )


def _build_message(
    cfg: Settings, to_addr: str, subject: str, body_text: str, body_html: str, now_utc: dt.datetime
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = Address(display_name=cfg.mail_from_name, addr_spec=cfg.mail_from)
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg["Date"] = format_datetime(now_utc)
    domain = cfg.mail_from.rsplit("@", 1)[-1].strip() if "@" in cfg.mail_from else None
    msg["Message-ID"] = make_msgid(domain=domain or None)
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(body_text)
    msg.add_alternative(body_html, subtype="html")
    return msg


def send_test(cfg: Settings, to_email: str) -> None:
    """Send one sample e-mail synchronously using the standard template and Mailer._connect()."""
    now_utc = dt.datetime.now(dt.timezone.utc)
    local = now_utc.astimezone(VN_TZ)
    subject = subject_line("Kiểm tra gửi email")
    rows = [
        ("Kiểm tra", "Cấu hình SMTP của MeetingOne"),
        ("Thời gian", f"{local:%H:%M %d/%m/%Y}"),
    ]
    text, html_body = render(
        to_email.split("@", 1)[0],
        "Kiểm tra cấu hình email",
        "Đây là email thử nghiệm từ hệ thống MeetingOne:",
        rows,
        ("Mở MeetingOne", cfg.app_url),
    )
    msg = _build_message(cfg, to_email, subject, text, html_body, now_utc)
    mailer = Mailer(None, cfg)
    smtp = mailer._connect()
    try:
        smtp.send_message(msg)
    finally:
        Mailer._close_quietly(smtp)


def _give_up(s: Session, row: m.EmailOutbox, reason: str) -> None:
    """Stop trying this e-mail and tell the organizer of its plan with the bell: an invitation that never left must
    not look sent. `reason` is already free of secrets (safe_error)."""
    row.attempts = MAX_ATTEMPTS
    row.last_error = reason
    log.error("e-mail %d (%s) given up: %s", row.email_id, row.kind, reason)
    if row.plan_id is None:
        return
    plan = s.get(m.MeetingPlan, row.plan_id)
    if plan is None or plan.organizer_user_id is None:
        return
    to_user = s.get(m.User, row.user_id)
    notify(
        s,
        plan.organizer_user_id,
        "meeting_mail_failed",
        {"title": plan.title, "to": to_user.display_name if to_user else None, "mail_kind": row.kind,
         "reason": reason},
        f"/plans/{plan.plan_id}",
    )


class Mailer:
    """Background worker that flushes email_outbox via SMTP."""

    def __init__(self, db: Database | None, cfg: Settings):
        self.db = db
        self.cfg = cfg
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._paused_until: dt.datetime | None = None

    def start(self) -> None:
        if not self.cfg.mail_on or (self._thread is not None and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="meetingone-mailer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("mailer tick failed")
            self._stop.wait(TICK_SECONDS)

    def tick(self, now: dt.datetime | None = None) -> None:
        if not self.cfg.mail_on or self.db is None:
            return
        if now is None:
            now_utc = dt.datetime.now(dt.timezone.utc)
        else:
            now_utc = (now if now.tzinfo is not None else now.replace(tzinfo=dt.timezone.utc)).astimezone(
                dt.timezone.utc
            )
        self._purge_old_sent(now_utc)
        self._expire_unsent(now_utc)
        if self._paused_until is not None and now_utc < self._paused_until:
            return
        self._send_batch(now_utc)

    def _expire_unsent(self, now_utc: dt.datetime) -> None:
        """An e-mail whose time passed (an invite or reminder for a meeting that has started) is never sent: say so
        to the organizer instead of dropping it quietly (an SMTP outage or a stopped server must not look like
        success)."""
        now_str = _iso(now_utc)
        with self.db.session() as s:
            rows = s.execute(
                select(m.EmailOutbox).where(
                    m.EmailOutbox.sent_at.is_(None),
                    m.EmailOutbox.attempts < MAX_ATTEMPTS,
                    m.EmailOutbox.expires_at.is_not(None),
                    m.EmailOutbox.expires_at <= now_str,
                )
            ).scalars().all()
            for row in rows:
                _give_up(s, row, EXPIRED_ERROR)

    def _purge_old_sent(self, now_utc: dt.datetime) -> None:
        cutoff = _iso(now_utc - dt.timedelta(days=KEEP_SENT_DAYS))
        with self.db.session() as s:
            s.execute(
                delete(m.EmailOutbox).where(
                    m.EmailOutbox.sent_at.is_not(None),
                    m.EmailOutbox.sent_at < cutoff,
                )
            )

    def _record_attempt(self, email_id: int, attempts: int, exc: Exception, now_utc: dt.datetime) -> str:
        err = safe_error(exc)
        new_attempts = attempts + 1
        next_try = _iso(now_utc + dt.timedelta(minutes=5 * (2 ** new_attempts)))
        with self.db.session() as s:
            row = s.get(m.EmailOutbox, email_id)
            if row is not None:
                row.attempts = new_attempts
                row.next_try_at = next_try
                row.last_error = err
                if new_attempts >= MAX_ATTEMPTS:
                    _give_up(s, row, err)
        return err

    def _still_wanted(self, email_id: int) -> bool:
        """Checked right before each send: the batch was read before connecting (up to 20 s), and an edit or a
        cancel in that window deletes or outdates the row (drop_unsent)."""
        with self.db.session() as s:
            row = s.get(m.EmailOutbox, email_id)
            if row is None or row.sent_at is not None:
                return False
            if row.plan_id is None or row.kind in AFTER_CANCEL_KINDS:
                return True
            plan = s.get(m.MeetingPlan, row.plan_id)
            return plan is not None and plan.status != "cancelled"

    def _connect(self) -> smtplib.SMTP:
        ctx = ssl.create_default_context()
        if self.cfg.smtp_port == 465:
            client: smtplib.SMTP = smtplib.SMTP_SSL(self.cfg.smtp_host, self.cfg.smtp_port, timeout=20, context=ctx)
        else:
            client = smtplib.SMTP(self.cfg.smtp_host, self.cfg.smtp_port, timeout=20)
            try:
                client.ehlo()
                client.starttls(context=ctx)
                client.ehlo()
            except Exception:
                self._close_quietly(client)
                raise
        if self.cfg.smtp_user:
            try:
                client.login(self.cfg.smtp_user, self.cfg.smtp_password)
            except Exception:
                self._close_quietly(client)
                raise
        return client

    @staticmethod
    def _close_quietly(smtp) -> None:
        try:
            smtp.quit()
        except Exception:
            try:
                smtp.close()
            except Exception:
                pass

    def _send_batch(self, now_utc: dt.datetime) -> None:
        now_str = _iso(now_utc)
        with self.db.session() as s:
            rows = s.execute(
                select(m.EmailOutbox, m.User.email)
                .join(m.User, m.User.user_id == m.EmailOutbox.user_id)
                .where(
                    m.EmailOutbox.sent_at.is_(None),
                    m.EmailOutbox.attempts < MAX_ATTEMPTS,
                    m.EmailOutbox.next_try_at <= now_str,
                    (m.EmailOutbox.expires_at.is_(None)) | (m.EmailOutbox.expires_at > now_str),
                )
                .order_by(m.EmailOutbox.created_at, m.EmailOutbox.email_id)
                .limit(BATCH_LIMIT)
            ).all()
            batch = [
                (row.email_id, email_addr, row.subject, row.body_text, row.body_html, row.attempts)
                for row, email_addr in rows
            ]

        if not batch:
            return

        reserved_ids = [item[0] for item in batch if _is_reserved_domain(item[1])]
        if reserved_ids:
            with self.db.session() as s:
                for eid in reserved_ids:
                    row = s.get(m.EmailOutbox, eid)
                    if row is not None:
                        row.attempts = MAX_ATTEMPTS
                        row.last_error = "reserved domain"

        sendable = [item for item in batch if not _is_reserved_domain(item[1])]
        if not sendable:
            return

        try:
            smtp = self._connect()
        except Exception as exc:
            log.warning("smtp connect failed: %s", safe_error(exc))
            self._paused_until = now_utc + dt.timedelta(seconds=PAUSE_SECONDS)
            return

        try:
            for email_id, to_addr, subject, body_text, body_html, attempts in sendable:
                if not self._still_wanted(email_id):
                    continue
                try:
                    try:
                        msg = _build_message(self.cfg, to_addr, subject, body_text, body_html, now_utc)
                        smtp.send_message(msg)
                    except smtplib.SMTPServerDisconnected:
                        raise
                    except smtplib.SMTPException as exc:
                        err = self._record_attempt(email_id, attempts, exc, now_utc)
                        log.warning("smtp send refused for email_id=%d: %s", email_id, err)
                        if hasattr(smtp, "rset"):
                            try:
                                smtp.rset()
                            except Exception:
                                self._close_quietly(smtp)
                                try:
                                    smtp = self._connect()
                                except Exception as conn_exc:
                                    log.warning("smtp reconnect failed: %s", safe_error(conn_exc))
                                    self._paused_until = now_utc + dt.timedelta(seconds=PAUSE_SECONDS)
                                    break
                        continue
                except (smtplib.SMTPServerDisconnected, OSError) as exc:
                    err = self._record_attempt(email_id, attempts, exc, now_utc)
                    log.warning("smtp connection dropped for email_id=%d: %s", email_id, err)
                    self._paused_until = now_utc + dt.timedelta(seconds=PAUSE_SECONDS)
                    break
                except Exception as exc:  # this one e-mail cannot be built or encoded: count it, send the others
                    err = self._record_attempt(email_id, attempts, exc, now_utc)
                    log.error("e-mail %d not sent: %s", email_id, err)
                    continue

                with self.db.session() as s:
                    row = s.get(m.EmailOutbox, email_id)
                    if row is not None:
                        row.sent_at = now_str
                        row.last_error = None
        finally:
            self._close_quietly(smtp)
