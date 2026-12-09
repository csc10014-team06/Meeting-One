"""Checkpoint 2 and My tasks: list/edit/approve/reject/add tasks, segment edit, confirm rules, read-only, delete."""
import json

import jsonschema
import pytest

from backend.settings import ROOT
from backend.tests.conftest import new_client, signup
from backend.tests.test_meetings_flow import upload, voice

A = "/api/v1"
SCHEMAS = ROOT / "docs" / "schemas"


@pytest.fixture
def done(app, client):
    """A processed meeting in review: host Long + participant Vy (both recognised by voice)."""
    host = client
    signup(host, "host@b.vn", "Long")
    vy = new_client(app)
    vy_user = signup(vy, "vy@b.vn", "Vy")
    voice(host)
    voice(vy)
    mid = upload(host, [vy_user["user_id"]]).json()["meeting_id"]
    app.state.jobs.wait_idle()
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    return {"host": host, "vy": vy, "mid": mid, "vy_id": vy_user["user_id"], "app": app}


def tasks(c, mid):
    r = c.get(f"{A}/meetings/{mid}/tasks")
    assert r.status_code == 200, r.text
    return r.json()


def test_tasks_document_follows_the_schemas(done):
    host, mid = done["host"], done["mid"]
    doc = tasks(host, mid)
    jsonschema.validate(doc, json.loads((SCHEMAS / "tasks.schema.json").read_text(encoding="utf-8")))
    tr = host.get(f"{A}/meetings/{mid}/transcript").json()
    jsonschema.validate(tr, json.loads((SCHEMAS / "transcript.schema.json").read_text(encoding="utf-8")))
    seg = {g["segment_id"]: g for g in tr["segments"]}
    for t in doc["tasks"]:
        assert t["status"] == "draft" and t["work_status"] is None and t["evidence"]
        for e in t["evidence"]:  # start/end for the player, quote is an exact substring
            assert e["start_ms"] == seg[e["segment_id"]]["start_ms"] and e["quote"] in seg[e["segment_id"]]["text"]
    assert host.get(f"{A}/meetings/{mid}/summary").json()["summary"]
    assert len(tasks(host, mid)["tasks"]) == len(tasks(done["vy"], mid)["tasks"])  # participants see them, read-only


def test_review_confirm_and_my_tasks(done):
    host, vy, mid, vy_id = done["host"], done["vy"], done["mid"], done["vy_id"]
    doc = tasks(host, mid)
    ids = [t["task_id"] for t in doc["tasks"]]
    assert vy.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "approved"}).status_code == 403
    assert host.post(f"{A}/meetings/{mid}/confirm").status_code == 409  # drafts left

    # approve the first, reassign it to Vy with a new deadline; reject the rest except one left unassigned
    r = host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "approved", "assignee": {"user_id": vy_id},
                                                            "deadline": "2026-11-20T23:59", "title": "Gửi bảng đối chiếu"})
    assert r.status_code == 200 and r.json()["assignee"]["user_id"] == vy_id and r.json()["assignee"]["display_name"] == "Vy"
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"deadline": "20/11"}).status_code == 422
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"confidence": 1}).status_code == 422  # read-only
    for tid in ids[2:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"status": "rejected"})
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}", json={"status": "approved", "assignee": None})
    r = host.post(f"{A}/meetings/{mid}/confirm")
    assert r.status_code == 409 and r.json()["error"]["details"]["unassigned_task_ids"] == [ids[1]]
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}", json={"assignee": {"user_id": vy_id}})

    # a manual task needs evidence copied exactly from a segment
    tr = host.get(f"{A}/meetings/{mid}/transcript").json()
    g = tr["segments"][0]
    assert host.post(f"{A}/meetings/{mid}/tasks", json={"title": "X", "evidence": []}).status_code == 422
    assert host.post(f"{A}/meetings/{mid}/tasks", json={"title": "X", "evidence": [{"segment_id": g["segment_id"], "quote": "không có"}]}).status_code == 422
    r = host.post(f"{A}/meetings/{mid}/tasks", json={"title": "Đặt phòng họp", "assignee_user_id": vy_id,
                                                     "evidence": [{"segment_id": g["segment_id"]}]})
    assert r.status_code == 201 and r.json()["source"] == "manual" and r.json()["evidence"][0]["quote"] == g["text"]
    manual_id = r.json()["task_id"]

    # segment edit keeps the id; refused while a quote would break
    broken = host.patch(f"{A}/meetings/{mid}/segments/{g['segment_id']}", json={"text": "khác hẳn"})
    assert broken.status_code == 409 and manual_id in broken.json()["error"]["details"]["task_ids"]

    assert vy.post(f"{A}/meetings/{mid}/confirm").status_code == 403
    r = host.post(f"{A}/meetings/{mid}/confirm")
    assert r.status_code == 200 and r.json()["review_state"] == "confirmed" and r.json()["confirmed_at"]
    # read-only after confirm
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"title": "Y"}).status_code == 409
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_01", json={"display_name": "Z"}).status_code == 409

    mine = vy.get(f"{A}/me/tasks").json()["items"]
    assert {t["task_id"] for t in mine} == {ids[0], ids[1], manual_id}
    assert all(t["work_status"] == "todo" and t["meeting"]["meeting_id"] == mid for t in mine)
    assert mine[0]["deadline"] == "2026-11-20T23:59" or mine[0]["deadline"] < "2026-11-20T23:59"  # sorted, nulls last
    assert host.get(f"{A}/me/tasks").json()["items"] == []
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 409  # already confirmed
    assert host.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "done"}).status_code == 404  # not assignee
    r = vy.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "in_progress"})
    assert r.status_code == 200 and r.json()["work_status"] == "in_progress"
    assert [t["task_id"] for t in vy.get(f"{A}/me/tasks", params={"status": "in_progress"}).json()["items"]] == [ids[0]]
    assert vy.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "blocked"}).status_code == 422


def test_tasks_not_ready_before_done(app, client):
    signup(client, "a@b.vn", "An")
    mid = upload(client).json()["meeting_id"]
    app.state.jobs.wait_idle()
    assert client.get(f"{A}/meetings/{mid}/tasks").status_code == 409
    assert client.get(f"{A}/meetings/{mid}/summary").json()["error"]["code"] == "not_ready"


def test_delete_meeting(done):
    host, vy, mid, app = done["host"], done["vy"], done["mid"], done["app"]
    folder = app.state.settings.data_dir / "meetings" / mid
    assert folder.exists()
    assert vy.delete(f"{A}/meetings/{mid}").status_code == 403
    assert host.delete(f"{A}/meetings/{mid}").status_code == 204
    assert not folder.exists()
    assert host.get(f"{A}/meetings/{mid}").status_code == 404


def test_confirm_approves_kept_drafts(done):
    """v2 review (D13): the host removes what is wrong, assigns the rest, and confirming approves the kept drafts."""
    host, vy, mid, vy_id = done["host"], done["vy"], done["mid"], done["vy_id"]
    ids = [t["task_id"] for t in tasks(host, mid)["tasks"]]
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "rejected"})
    for tid in ids[1:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": None})
    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 409 and r.json()["error"]["details"]["draft_task_ids"] == []
    assert r.json()["error"]["details"]["unassigned_task_ids"] == ids[1:]
    for tid in ids[1:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": {"user_id": vy_id}})
    assert vy.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 403
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"unknown": 1}).status_code == 422
    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 200 and r.json()["review_state"] == "confirmed"
    after = {t["task_id"]: t for t in tasks(host, mid)["tasks"]}
    assert after[ids[0]]["status"] == "rejected" and after[ids[0]]["work_status"] is None
    assert all(after[t]["status"] == "approved" and after[t]["work_status"] == "todo" for t in ids[1:])
    assert {t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]} == set(ids[1:])


def test_guest_assignee_confirm_and_project_lists(done):
    """D16: a task can go to a guest; confirm accepts it; it shows in the project with the guest's name, never in
    anyone's My tasks and never as a notification."""
    host, vy, mid, vy_id, app = done["host"], done["vy"], done["mid"], done["vy_id"], done["app"]
    gid = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Cô Hoa"}).json()["guests"][0]["guest_id"]
    other = host.post(f"{A}/meetings", files={"file": ("b.wav", b"RIFF", "audio/wav")},
                      data={"meeting_date": "2026-11-17", "guest_names": ["Tú"]}).json()
    app.state.jobs.wait_idle()
    other_gid = other["guests"][0]["guest_id"]
    ids = [t["task_id"] for t in tasks(host, mid)["tasks"]]

    r = host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"assignee": {"guest_id": gid}})
    assert r.status_code == 200
    assert r.json()["assignee"] == {"speaker_id": None, "display_name": "Cô Hoa", "user_id": None, "guest_id": gid}
    both = host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"assignee": {"guest_id": gid, "user_id": vy_id}})
    assert both.status_code == 422
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"assignee": {"guest_id": other_gid}}).status_code == 422
    # switching to an account clears the guest, and back
    r = host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}", json={"assignee": {"guest_id": gid}})
    r = host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}", json={"assignee": {"user_id": vy_id}})
    assert r.json()["assignee"]["guest_id"] is None and r.json()["assignee"]["user_id"] == vy_id
    for tid in ids[2:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"status": "rejected"})
    # a manual task for the guest
    g = host.get(f"{A}/meetings/{mid}/transcript").json()["segments"][0]
    r = host.post(f"{A}/meetings/{mid}/tasks", json={"title": "Gửi tài liệu", "assignee_guest_id": gid,
                                                     "evidence": [{"segment_id": g["segment_id"]}]})
    assert r.status_code == 201 and r.json()["assignee"]["guest_id"] == gid
    assert host.post(f"{A}/meetings/{mid}/tasks", json={"title": "X", "assignee_guest_id": gid, "assignee_user_id": vy_id,
                                                        "evidence": [{"segment_id": g["segment_id"]}]}).status_code == 422
    manual = r.json()["task_id"]
    assert host.delete(f"{A}/meetings/{mid}/guests/{gid}").json()["error"]["details"]["task_ids"] == [ids[0], manual]

    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 200, r.text
    assert [t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]] == [ids[1]]
    assert host.get(f"{A}/me/tasks").json()["items"] == []
    assert [n["params"]["count"] for n in vy.get(f"{A}/me/notifications").json()["items"]
            if n["kind"] == "tasks_assigned"] == [1]

    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [vy_id]}).json()["project_id"]
    assert host.put(f"{A}/meetings/{mid}/project", json={"project_id": pid}).status_code == 200  # after confirm
    ov = vy.get(f"{A}/projects/{pid}/overview").json()
    guest_tasks = [t for t in ov["tasks"] if t["assignee"]["guest_id"] == gid]
    assert {t["task_id"] for t in guest_tasks} == {ids[0], manual}
    assert all(t["assignee"]["display_name"] == "Cô Hoa" and t["assignee"]["user_id"] is None for t in guest_tasks)
    assert {x["display_name"] for x in ov["by_member"]} == {"Long", "Vy"}


def test_naming_a_speaker_as_guest_moves_its_tasks(done):
    host, mid = done["host"], done["mid"]
    gid = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Cô Hoa"}).json()["guests"][0]["guest_id"]
    before = next(t["assignee"] for t in tasks(host, mid)["tasks"] if t["assignee"]["speaker_id"])
    spk = before["speaker_id"]
    assert before["user_id"] is not None and before["guest_id"] is None  # recognised by voice: an account first
    assert host.put(f"{A}/meetings/{mid}/speakers/{spk}", json={"guest_id": gid}).status_code == 200
    mine = [t["assignee"] for t in tasks(host, mid)["tasks"] if t["assignee"]["speaker_id"] == spk]
    assert mine and all(a == {"speaker_id": spk, "display_name": "Cô Hoa", "user_id": None, "guest_id": gid}
                        for a in mine)
    host.put(f"{A}/meetings/{mid}/speakers/{spk}", json={"display_name": "Ai đó"})  # free text clears the guest
    mine = [t["assignee"] for t in tasks(host, mid)["tasks"] if t["assignee"]["speaker_id"] == spk]
    assert all(a["guest_id"] is None and a["user_id"] is None and a["display_name"] == "Ai đó" for a in mine)


def test_ai_names_map_to_guests_but_stay_drafts(app, client):
    """save_transcript / save_tasks: an AI name equal to a guest (any case, NFD) -> the guest, never an account; an
    unknown or ambiguous name -> no assignee (P02); every task stays draft (rule 1)."""
    import unicodedata

    from backend.db import models as m
    from backend.db import repo
    from backend.tests.test_meetings_flow import upload_with_guests
    host = client
    signup(host, "host@b.vn", "Long")
    tu1, tu2 = new_client(app), new_client(app)
    ids = [signup(tu1, "t1@b.vn", "Tuấn", ["Tú"])["user_id"],  # two people nicknamed "Tú"
           signup(tu2, "t2@b.vn", "Tùng", ["Tú"])["user_id"]]
    mid = upload_with_guests(host, ["Cô Hoa"], ids).json()["meeting_id"]
    app.state.jobs.wait_idle()
    ev = [{"segment_id": "seg_0001", "quote": "báo cáo"}]

    def task(tid, sid, name):
        return {"task_id": tid, "title": "Viết báo cáo", "assignee": {"speaker_id": sid, "display_name": name},
                "deadline": None, "deadline_text": None, "confidence": 0.9, "evidence": ev}
    with app.state.db.session() as s:
        mt = s.get(m.Meeting, mid)
        gid = mt.guests[0].guest_id
        repo.save_transcript(s, mt, {
            "speakers": [{"speaker_id": "spk_01", "display_name": "cô hoa"},
                         {"speaker_id": "spk_02", "display_name": None}],
            "segments": [{"segment_id": "seg_0001", "speaker_id": "spk_01", "start_ms": 0, "end_ms": 1500,
                          "text": "Tôi viết báo cáo."}],
            "audio": {}}, {})
        sp = s.get(m.Speaker, (mid, "spk_01"))
        assert (sp.guest_id, sp.user_id, sp.display_name) == (gid, None, "Cô Hoa")
        repo.save_tasks(s, mt, {"tasks": [
            task("task_001", None, unicodedata.normalize("NFD", "CÔ HOA")),  # by name
            task("task_002", "spk_01", "Cô Hoa"),                               # via the speaker
            task("task_003", None, "Ai đó"),                                    # unknown
            task("task_004", None, "Tú"),                                       # ambiguous: two nicknames
            task("task_005", "spk_02", None)]})
        got = {t.task_id: ((t.assignees[0].guest_id, t.assignees[0].user_id) if t.assignees else (None, None))
               + (t.review_status,) for t in s.query(m.Task).filter(m.Task.meeting_id == mid)}
        assert got == {"task_001": (gid, None, "draft"), "task_002": (gid, None, "draft"),
                       "task_003": (None, None, "draft"), "task_004": (None, None, "draft"),
                       "task_005": (None, None, "draft")}
        s.rollback()


def test_multi_assignees_review_confirm_and_guest_status(done):
    """D17: several assignees per task (accounts + guests), the "everyone" list, confirm blockers, notifications to
    every account assignee, each person's own status, and the host setting a guest's status."""
    host, vy, mid, vy_id, app = done["host"], done["vy"], done["mid"], done["vy_id"], done["app"]
    host_id = host.get(f"{A}/me").json()["user_id"]
    mt = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Cô Hoa"}).json()
    gid = mt["guests"][0]["guest_id"]
    ids = [t["task_id"] for t in tasks(host, mid)["tasks"]]
    url = f"{A}/meetings/{mid}/tasks"

    # "everyone" = every participant + every guest, in the order given
    everyone = [{"user_id": p["user_id"]} for p in mt["participants"]] + [{"guest_id": g["guest_id"]} for g in mt["guests"]]
    r = host.patch(f"{url}/{ids[0]}", json={"assignees": everyone})
    assert r.status_code == 200, r.text
    got = r.json()
    assert [(a["user_id"], a["guest_id"]) for a in got["assignees"]] == [(host_id, None), (vy_id, None), (None, gid)]
    assert got["assignees"][2]["display_name"] == "Cô Hoa" and all(a["work_status"] is None for a in got["assignees"])
    assert got["assignee"] == {k: got["assignees"][0][k] for k in ("speaker_id", "display_name", "user_id", "guest_id")}
    # remove one person: the list is replaced
    r = host.patch(f"{url}/{ids[0]}", json={"assignees": [{"user_id": vy_id}, {"guest_id": gid}]})
    assert [a["display_name"] for a in r.json()["assignees"]] == ["Vy", "Cô Hoa"]
    # invalid lists
    for bad in ([{"user_id": vy_id}, {"user_id": vy_id}], [{"user_id": vy_id, "guest_id": gid}], [{}],
                [{"user_id": 99999}], [{"guest_id": 99999}], [{"user_id": i} for i in range(1, 32)]):
        assert host.patch(f"{url}/{ids[0]}", json={"assignees": bad}).status_code == 422, bad
    assert host.patch(f"{url}/{ids[0]}", json={"assignees": [], "assignee": None}).status_code == 422
    assert [a["display_name"] for a in tasks(host, mid)["tasks"][0]["assignees"]] == ["Vy", "Cô Hoa"]  # unchanged
    # the old single form still works as a 1-item list
    r = host.patch(f"{url}/{ids[1]}", json={"assignee": {"user_id": vy_id}})
    assert [a["user_id"] for a in r.json()["assignees"]] == [vy_id]
    r = host.patch(f"{url}/{ids[2]}", json={"assignees": []})
    assert r.json()["assignees"] == [] and r.json()["assignee"]["user_id"] is None
    # POST with several people
    g = host.get(f"{A}/meetings/{mid}/transcript").json()["segments"][0]
    r = host.post(url, json={"title": "Đặt phòng", "assignees": [{"guest_id": gid}, {"user_id": host_id}],
                             "evidence": [{"segment_id": g["segment_id"]}]})
    assert r.status_code == 201 and [a["guest_id"] for a in r.json()["assignees"]] == [gid, None]
    manual = r.json()["task_id"]
    assert host.post(url, json={"title": "X", "assignees": [{"user_id": vy_id}], "assignee_user_id": vy_id,
                                "evidence": [{"segment_id": g["segment_id"]}]}).status_code == 422
    jsonschema.validate(tasks(host, mid), json.loads((SCHEMAS / "tasks.schema.json").read_text(encoding="utf-8")))
    # the guest is on two tasks: it cannot be removed
    assert host.delete(f"{A}/meetings/{mid}/guests/{gid}").json()["error"]["details"]["task_ids"] == [ids[0], manual]
    # the host's guest-status endpoint only works after confirm
    assert host.patch(f"{url}/{ids[0]}/assignees/guest/{gid}", json={"work_status": "done"}).status_code == 409

    # confirm blockers: no assignee, or an AI name nobody resolved (a row without account or guest)
    from backend.db import models as m
    with app.state.db.session() as s:
        t = s.get(m.Task, (mid, ids[1]))
        t.assignees.append(m.TaskAssignee(meeting_id=mid, task_id=ids[1], position=2, display_name="Ai đó"))
    for tid in ids[3:]:
        host.patch(f"{url}/{tid}", json={"status": "rejected"})
    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 409 and r.json()["error"]["details"]["unassigned_task_ids"] == [ids[1], ids[2]]
    host.patch(f"{url}/{ids[1]}", json={"assignees": [{"user_id": vy_id}, {"user_id": host_id}]})
    host.patch(f"{url}/{ids[2]}", json={"assignees": [{"user_id": vy_id}]})
    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 200, r.text

    after = {t["task_id"]: t for t in tasks(host, mid)["tasks"]}
    assert all(a["work_status"] == "todo" for tid in (ids[0], ids[1], ids[2], manual) for a in after[tid]["assignees"])
    assert after[ids[0]]["work_status"] == "todo" and after[ids[3]]["work_status"] is None
    # every account assignee gets one tasks_assigned with their own count (the host confirmed: no self-notification)
    assert [n["params"]["count"] for n in vy.get(f"{A}/me/notifications").json()["items"]
            if n["kind"] == "tasks_assigned"] == [3]
    assert "tasks_assigned" not in [n["kind"] for n in host.get(f"{A}/me/notifications").json()["items"]]

    # My tasks: one item per (task, me), with my own status
    assert {t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]} == {ids[0], ids[1], ids[2]}
    assert {t["task_id"] for t in host.get(f"{A}/me/tasks").json()["items"]} == {ids[1], manual}
    r = vy.patch(f"{A}/me/tasks/{mid}/{ids[1]}", json={"work_status": "done", "progress_note": "xong phần em"})
    assert r.status_code == 200 and r.json()["work_status"] == "done" and r.json()["column"] == "done"
    assert r.json()["progress_note"] == "xong phần em"
    mine_host = next(t for t in host.get(f"{A}/me/tasks").json()["items"] if t["task_id"] == ids[1])
    assert mine_host["work_status"] == "todo" and mine_host["column"] == "todo" and mine_host["progress_note"] is None
    t1 = next(t for t in tasks(host, mid)["tasks"] if t["task_id"] == ids[1])
    assert t1["work_status"] == "in_progress" and [a["work_status"] for a in t1["assignees"]] == ["done", "todo"]
    done_n = [n["params"] for n in host.get(f"{A}/me/notifications").json()["items"] if n["kind"] == "task_done"]
    assert done_n == [{"task_title": t1["title"], "by": "Vy", "done_all": False}]

    # the host sets the guest's part; guest rows only, host only
    gurl = f"{url}/{ids[0]}/assignees/guest/{gid}"
    assert vy.patch(gurl, json={"work_status": "done"}).status_code == 403
    assert host.patch(f"{url}/{ids[1]}/assignees/guest/{gid}", json={"work_status": "done"}).status_code == 404
    assert host.patch(gurl, json={"work_status": "late"}).status_code == 422
    assert host.patch(gurl, json={}).status_code == 422
    assert host.patch(f"{url}/{ids[3]}/assignees/guest/{gid}", json={"work_status": "done"}).status_code == 409  # removed
    r = host.patch(gurl, json={"work_status": "done", "progress_note": " đã gửi "})
    assert r.status_code == 200
    assert [(a["guest_id"], a["work_status"], a["progress_note"]) for a in r.json()["assignees"]] == \
        [(None, "todo", None), (gid, "done", "đã gửi")]
    assert r.json()["work_status"] == "in_progress"  # Vy is not done yet
    vy.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "done"})
    assert next(t for t in tasks(host, mid)["tasks"] if t["task_id"] == ids[0])["work_status"] == "done"
    assert [n["params"]["done_all"] for n in host.get(f"{A}/me/notifications").json()["items"]
            if n["kind"] == "task_done"][0] is True
