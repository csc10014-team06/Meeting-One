"""Demo data: the 7 team accounts and ONE pre-processed meeting from data/samples, labelled as such (D07).

    python -m backend.seed                      (from meetingone/, uses DATA_DIR from .env)
    python -m backend.seed --password <pw>      (password of the demo accounts; default below, test value only)
    python -m backend.seed --test-meeting       (also: a test project + a 15-minute meeting hosted by Truyền)

The labelled meeting is in review (host: Long), so the demo can show checkpoint 2 without calling any API.
Its audio is a generated tone of the right length (the real recordings never go to Git, D06)."""
from __future__ import annotations

import argparse
import json
import subprocess

from ai.speech.audio import ffmpeg_exe

from .db import models as m
from .db import repo
from .db.session import Database, upgrade
from .services import security, storage
from .settings import ROOT, Settings

DEMO_PASSWORD = "matkhau-123"  # demo accounts on localhost only; change with --password
TEAM = [  # display_name, full name, email key, nicknames
    ("Long", "Trần Hoàng Long", "long", []),
    ("N.Nhật", "Nguyễn Phạm Minh Nhật", "nnhat", ["Nhật Nguyễn"]),
    ("Truyền", "Lê Phúc Truyền", "truyen", []),
    ("M.Nhật", "Đặng Minh Nhật", "mnhat", ["Nhật Đặng"]),
    ("Hân", "Huỳnh Thị Gia Hân", "han", []),
    ("Diệu", "Sơn Phương Diệu", "dieu", []),
    ("Vy", "Thái Hà Vy", "vy", []),
]
SAMPLE = "meetingone_demo_003"
TEST_SAMPLE = "meetingone_demo_004"   # invented 15-minute meeting, for testing the app by hand
TEST_ID = "mtg_demo_004"
TEST_PROJECT = "Chuẩn bị demo cuối kỳ"
DEMO_ID = "mtg_demo_003"
DEMO_PROJECT = "MeetingOne – CS252"


def seed(settings: Settings, password: str = DEMO_PASSWORD) -> dict:
    upgrade(settings.db_url)
    db = Database(settings.db_url)
    out = {"users": [], "meeting": None, "project": None}
    with db.session() as s:
        users = {}
        for display, full, key, nicks in TEAM:
            email = f"{key}@meetingone.test"
            u = s.query(m.User).filter(m.User.email == email).one_or_none()
            if u is None:
                u = m.User(email=email, password_hash=security.hash_password(password), full_name=full, display_name=display)
                u.nicknames = [m.Nickname(nickname=n) for n in nicks]
                s.add(u)
                s.flush()
                out["users"].append(email)
            users[display] = u
        project = s.query(m.Project).filter(m.Project.name == DEMO_PROJECT).one_or_none()
        if project is None:
            project = m.Project(name=DEMO_PROJECT, description="CS252 course project, team of 7",
                                start_date="2026-10-20", end_date="2026-12-20", owner_user_id=users["Long"].user_id)
            s.add(project)
            s.flush()
            out["project"] = DEMO_PROJECT
        have = {x.user_id for x in project.members}
        for u in users.values():
            if u.user_id not in have:
                project.members.append(m.ProjectMember(user_id=u.user_id,
                                                       role="owner" if u.user_id == project.owner_user_id else "member"))
        s.flush()
        if s.get(m.Meeting, DEMO_ID) is None:
            tr = json.loads((ROOT / "data" / "samples" / f"{SAMPLE}.transcript.json").read_text(encoding="utf-8"))
            tk = json.loads((ROOT / "data" / "samples" / f"{SAMPLE}.tasks.json").read_text(encoding="utf-8"))
            tr["meeting_id"] = tk["meeting_id"] = DEMO_ID
            audio = _tone(settings, DEMO_ID, tr["audio"]["duration_ms"])
            host = users["Long"]
            mt = m.Meeting(meeting_id=DEMO_ID, title="[Demo xử lý sẵn] Họp nhóm 29/10", meeting_date=tr["meeting_date"],
                           audio_path=str(audio), playback_path=str(audio), audio_file_name=tr["audio"]["file_name"],
                           audio_duration_ms=tr["audio"]["duration_ms"], status="done", progress=100,
                           review_state="in_review", host_user_id=host.user_id, is_demo=1, started_at=m.now_iso(),
                           project_id=project.project_id,
                           finished_at=m.now_iso())
            mt.participants = [m.Participant(user_id=u.user_id, role="host" if u is host else "member") for u in users.values()]
            s.add(mt)
            s.flush()
            repo.save_transcript(s, mt, tr, {"speakers": []})
            repo.save_tasks(s, mt, tk)
            repo.save_run(s, DEMO_ID, "llm", "pre-processed sample (D07)", m.now_iso(), True, {"sample": SAMPLE})
            out["meeting"] = DEMO_ID
    db.engine.dispose()
    return out


def _tone(settings: Settings, meeting_id: str, duration_ms: int):
    """A quiet tone of the meeting's length as its audio (the real recordings never go to Git, D06)."""
    folder = storage.meeting_dir(settings.data_dir, meeting_id)
    folder.mkdir(parents=True, exist_ok=True)
    audio = folder / "playback.m4a"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=330:duration={duration_ms / 1000}", "-af", "volume=0.15", "-ac", "1", "-c:a", "aac",
                    "-b:a", "32k", "-movflags", "+faststart", str(audio)], check=True)
    return audio


def seed_test_meeting(settings: Settings) -> dict:
    """A test project owned by Truyền with the 7 accounts, and one labelled 15-minute meeting he hosts, waiting for his
    review (checkpoint 2). Transcript and tasks are invented (data/samples/meetingone_demo_004); the audio is a tone.
    Needs the 7 demo accounts (seed() first). Idempotent."""
    db = Database(settings.db_url)
    out = {"project": None, "meeting": None}
    with db.session() as s:
        users = {}
        for display, _, key, _ in TEAM:
            u = s.query(m.User).filter(m.User.email == f"{key}@meetingone.test").one_or_none()
            if u is None:
                raise SystemExit(f"{key}@meetingone.test is missing: run python -m backend.seed first")
            users[display] = u
        host = users["Truyền"]
        project = s.query(m.Project).filter(m.Project.name == TEST_PROJECT).one_or_none()
        if project is None:
            project = m.Project(name=TEST_PROJECT, description="[Dữ liệu thử] Dự án để test app bằng tay",
                                start_date="2026-12-01", end_date="2026-12-19", owner_user_id=host.user_id)
            project.members = [m.ProjectMember(user_id=u.user_id, role="owner" if u is host else "member")
                               for u in users.values()]
            s.add(project)
            s.flush()
            out["project"] = TEST_PROJECT
        if s.get(m.Meeting, TEST_ID) is None:
            tr = json.loads((ROOT / "data" / "samples" / f"{TEST_SAMPLE}.transcript.json").read_text(encoding="utf-8"))
            tk = json.loads((ROOT / "data" / "samples" / f"{TEST_SAMPLE}.tasks.json").read_text(encoding="utf-8"))
            tr["meeting_id"] = tk["meeting_id"] = TEST_ID
            audio = _tone(settings, TEST_ID, tr["audio"]["duration_ms"])
            mt = m.Meeting(meeting_id=TEST_ID, title="[Dữ liệu thử] Họp chuẩn bị demo cuối kỳ",
                           meeting_date=tr["meeting_date"], audio_path=str(audio), playback_path=str(audio),
                           audio_file_name=tr["audio"]["file_name"], audio_duration_ms=tr["audio"]["duration_ms"],
                           status="done", progress=100, review_state="in_review", host_user_id=host.user_id,
                           is_demo=1, started_at=m.now_iso(), finished_at=m.now_iso(),
                           project_id=project.project_id)
            mt.participants = [m.Participant(user_id=u.user_id, role="host" if u is host else "member")
                               for u in users.values()]
            s.add(mt)
            s.flush()
            repo.save_transcript(s, mt, tr, {"speakers": []})
            repo.save_tasks(s, mt, tk)
            repo.save_run(s, TEST_ID, "llm", "invented test meeting", m.now_iso(), True, {"sample": TEST_SAMPLE})
            out["meeting"] = TEST_ID
    db.engine.dispose()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Create demo accounts and a labelled pre-processed meeting")
    ap.add_argument("--password", default=DEMO_PASSWORD, help="password of the demo accounts (min 8 characters)")
    ap.add_argument("--test-meeting", action="store_true",
                    help="also create a test project and a 15-minute meeting hosted by Truyền, waiting for review")
    a = ap.parse_args(argv)
    if len(a.password) < 8:
        ap.error("password must have at least 8 characters")
    cfg = Settings.from_env()
    r = seed(cfg, a.password)
    print(f"created {len(r['users'])} account(s): {', '.join(r['users']) or '-'}; project: {r['project'] or 'already there'}; demo meeting: {r['meeting'] or 'already there'}")
    if a.test_meeting:
        r = seed_test_meeting(cfg)
        print(f"test project: {r['project'] or 'already there'}; test meeting: {r['meeting'] or 'already there'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
