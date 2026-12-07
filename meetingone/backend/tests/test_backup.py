"""Backup while the app runs, restore into another folder (paths rewritten), keep the newest N, refuse overwrite."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import backup
from backend.app import create_app
from backend.services.pipeline_adapter import FakeAdapter
from backend.tests.conftest import PASSWORD, new_client, signup
from backend.tests.test_meetings_flow import upload, voice

A = "/api/v1"


def test_backup_and_restore_elsewhere(app, client, settings, tmp_path):
    signup(client, "a@b.vn", "An")
    voice(client)
    mid = upload(client).json()["meeting_id"]
    app.state.jobs.wait_idle()
    before = client.get(f"{A}/meetings/{mid}").json()
    root = tmp_path / "backups"
    copy = backup.backup(settings, root, keep=7)  # the app is still open (WAL)
    assert (copy / "meetingone.db").is_file() and (copy / "meetings" / mid).is_dir() and (copy / "voice").is_dir()

    new_dir = tmp_path / "other-machine" / "var"
    r = backup.restore(copy, new_dir)
    assert r["meetings"] == 1 and r["users"] == 1 and r["moved_aside"] is None

    app2 = create_app(replace(settings, data_dir=new_dir), FakeAdapter(delay=0))
    with TestClient(app2, base_url="http://127.0.0.1:8000") as c2:
        assert c2.post(f"{A}/auth/login", json={"email": "a@b.vn", "password": PASSWORD}).status_code == 200
        after = c2.get(f"{A}/meetings/{mid}").json()
        assert after["title"] == before["title"] and after["status"] == before["status"]
        audio = c2.get(f"{A}/meetings/{mid}/audio")
        assert audio.status_code == 200 and len(audio.content) > 0   # file paths now point into new_dir
        assert c2.get(f"{A}/me/voice-sample/audio").status_code == 200


def test_keep_newest_and_refuse_overwrite(app, client, settings, tmp_path):
    signup(client, "a@b.vn", "An")
    root = tmp_path / "b"
    names = []
    for i in range(3):
        folder = root / f"2026-12-0{i + 1}_010000"
        folder.mkdir(parents=True)
        (folder / "meetingone.db").write_bytes(b"")
        names.append(folder.name)
    (root / "not-a-backup").mkdir()
    newest = backup.backup(settings, root, keep=2)
    assert [p.name for p in backup.copies(root)] == [names[2], newest.name]
    assert (root / "not-a-backup").is_dir()                       # only dated copies are pruned

    target = tmp_path / "busy"
    target.mkdir()
    (target / "keep.txt").write_text("old", encoding="utf-8")
    with pytest.raises(SystemExit):
        backup.restore(newest, target)
    r = backup.restore(newest, target, force=True)
    assert Path(r["moved_aside"], "keep.txt").read_text(encoding="utf-8") == "old"  # moved aside, not deleted
    assert (target / "meetingone.db").is_file()


def test_cli_list_and_backup(app, client, settings, tmp_path, monkeypatch, capsys):
    signup(new_client(app), "a@b.vn", "An")
    monkeypatch.setenv("DATA_DIR", str(settings.data_dir))
    monkeypatch.setattr(backup.Settings, "from_env", classmethod(lambda cls, env_file=None: settings))
    assert backup.main(["--dir", str(tmp_path / "bk"), "--keep", "3"]) == 0
    assert backup.main(["--dir", str(tmp_path / "bk"), "--list"]) == 0
    out = capsys.readouterr().out
    assert "users=1" in out and "keeping 3" in out
