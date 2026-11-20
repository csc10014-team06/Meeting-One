"""Bulk voice-sample import (person from the file name, never guessed) and re-matching voices at checkpoint 1."""
from pathlib import Path

from backend.db import models as m
from backend.db.session import Database
from backend.import_voices import import_folder, person_key
from backend.tests.conftest import new_client, signup, wav_bytes

A = "/api/v1"


def test_person_key():
    assert person_key("nnhat_01") == "nnhat"
    assert person_key("Long-2") == "long"
    assert person_key("Diệu") == "dieu"
    assert person_key("truyen 03") == "truyen"


def write(folder: Path, name: str, seconds: float) -> None:
    (folder / name).write_bytes(wav_bytes(seconds))


def test_import_folder(client, settings, tmp_path):
    signup(client, "long@x.vn", "Long")
    signup(new_client(client.app), "nnhat@x.vn", "N.Nhật", ["Nhật Nguyễn"])
    signup(new_client(client.app), "mnhat@x.vn", "M.Nhật", ["Nhật Đặng"])
    signup(new_client(client.app), "vy@x.vn", "Vy")
    src = tmp_path / "voices"
    src.mkdir()
    write(src, "long_01.wav", 12)
    write(src, "long_02.wav", 10)        # two clips -> 22 s together
    write(src, "nnhat_01.wav", 21)
    write(src, "nhat_01.wav", 21)        # ambiguous: N.Nhật or M.Nhật
    write(src, "zed_01.wav", 21)         # nobody
    write(src, "vy_01.wav", 6)           # too short in total
    (src / "notes.txt").write_text("not audio")

    dry = import_folder(settings, src, dry_run=True)
    assert {r.file.name: r.status for r in dry.rows}["long_01.wav"] == "ok (dry run)"
    db = Database(settings.db_url)
    with db.session() as s:
        assert s.query(m.VoiceSample).count() == 0

    p = import_folder(settings, src)
    st = {r.file.name: r.status for r in p.rows}
    assert st["long_01.wav"] == st["long_02.wav"] == st["nnhat_01.wav"] == "imported"
    assert st["nhat_01.wav"].startswith("skipped: name fits") and "M.Nhật" in st["nhat_01.wav"]
    assert st["zed_01.wav"] == "skipped: name fits no account"
    assert st["vy_01.wav"].startswith("skipped: Vy has only 6 s")
    assert "notes.txt" not in st
    with db.session() as s:
        long = s.query(m.User).filter_by(email="long@x.vn").one()
        v = long.active_sample
        assert len(long.voice_samples) == 1 and Path(v.file_path).exists() and 21_000 <= v.duration_ms <= 23_000
    assert client.get(f"{A}/me").json()["has_voice_sample"] is True

    import_folder(settings, src)  # running it again replaces, it does not pile up
    with db.session() as s:
        assert s.query(m.VoiceSample).count() == 2  # Long + N.Nhật
    assert len(list((settings.data_dir / "voice").rglob("*.wav"))) == 2
    db.engine.dispose()


def test_rematch_after_import(app, client, settings, tmp_path):
    h = signup(client, "long@x.vn", "Long")
    vy_c = new_client(app)
    vy = signup(vy_c, "vy@x.vn", "Vy")
    r = client.post(f"{A}/meetings", files={"file": ("hop.wav", wav_bytes(6), "audio/wav")},
                    data={"title": "Họp", "meeting_date": "2026-11-16", "participant_ids": str(vy["user_id"])})
    mid = r.json()["meeting_id"]
    app.state.jobs.wait_idle()
    sp = client.get(f"{A}/meetings/{mid}/speakers").json()["speakers"]
    assert all(x["display_name"] is None for x in sp)  # nobody had a sample: nothing named

    assert vy_c.post(f"{A}/meetings/{mid}/speakers/rematch").status_code == 403  # host only
    client.put(f"{A}/meetings/{mid}/speakers/spk_02", json={"display_name": "Khách"})  # the host's own choice stays

    src = tmp_path / "voices"
    src.mkdir()
    write(src, "long_01.wav", 21)
    write(src, "vy_01.wav", 21)
    import_folder(settings, src)
    r = client.post(f"{A}/meetings/{mid}/speakers/rematch")
    assert r.status_code == 200, r.text
    body = r.json()
    names = {x["speaker_id"]: (x["display_name"], x["named_by"]) for x in body["speakers"]}
    assert names["spk_01"] == ("Long", "voice_profile")
    assert names["spk_02"] == ("Khách", "reviewer")      # not overwritten
    assert body["speakers"][0]["user_id"] == h["user_id"] and body["speakers"][0]["match_score"]
    assert body["without_sample"] == []

    client.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    assert client.post(f"{A}/meetings/{mid}/speakers/rematch").status_code == 409  # only at checkpoint 1


def test_team_handles(client, settings, tmp_path):
    """Files named with the team handles (nhat_npm = N.Nhật, nhat_dm = M.Nhật) go to the right person."""
    signup(client, "nnhat@x.vn", "N.Nhật")
    signup(new_client(client.app), "mnhat@x.vn", "M.Nhật")
    src = tmp_path / "voices"
    src.mkdir()
    write(src, "nhat_npm.wav", 21)
    write(src, "nhat_dm.wav", 21)
    p = import_folder(settings, src)
    assert {r.file.name: (r.who, r.status) for r in p.rows} == {
        "nhat_npm.wav": ("N.Nhật", "imported"), "nhat_dm.wav": ("M.Nhật", "imported")}
