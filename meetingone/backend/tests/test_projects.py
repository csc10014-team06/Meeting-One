"""Projects, task manager (4 columns, note, flag), host resolving flags and the notification bell (D15)."""
import pytest

from backend.tests.conftest import new_client, signup
from backend.tests.test_meetings_flow import upload, voice

A = "/api/v1"


def kinds(c):
    return [n["kind"] for n in c.get(f"{A}/me/notifications").json()["items"]]


@pytest.fixture
def team(app, client):
    host = client
    h = signup(host, "long@b.vn", "Long")
    vy, an, out = new_client(app), new_client(app), new_client(app)
    vy_u, an_u = signup(vy, "vy@b.vn", "Vy"), signup(an, "an@b.vn", "An")
    signup(out, "x@b.vn", "Xa")
    for c in (host, vy, an):
        voice(c)
    return {"host": host, "vy": vy, "an": an, "out": out, "h": h, "vy_id": vy_u["user_id"], "an_id": an_u["user_id"]}


def test_projects_crud_and_access(team):
    host, vy, out = team["host"], team["vy"], team["out"]
    r = host.post(f"{A}/projects", json={"name": "Library app", "description": "Sprint work",
                                         "start_date": "2026-11-01", "end_date": "2026-12-20",
                                         "member_ids": [team["vy_id"]]})
    assert r.status_code == 201, r.text
    p = r.json()
    pid = p["project_id"]
    assert p["my_role"] == "owner" and [x["display_name"] for x in p["members"]] == ["Long", "Vy"]
    assert p["stats"] == {"meetings": 0, "tasks": 0, "done": 0, "open": 0, "flagged": 0, "progress": 0.0,
                          "last_meeting_date": None}
    assert host.post(f"{A}/projects", json={"name": "x", "start_date": "2026-12-01", "end_date": "2026-11-01"}).status_code == 422
    assert host.post(f"{A}/projects", json={"name": ""}).status_code == 422
    assert "project_added" in kinds(vy)

    assert vy.get(f"{A}/projects/{pid}").json()["my_role"] == "member"
    assert out.get(f"{A}/projects/{pid}").status_code == 404           # not a member: 404, no leak
    assert out.get(f"{A}/projects").json()["items"] == []
    assert vy.patch(f"{A}/projects/{pid}", json={"name": "Mine"}).status_code == 403   # owner only
    assert host.patch(f"{A}/projects/{pid}", json={"name": "Library management app"}).json()["name"] == \
        "Library management app"

    r = host.post(f"{A}/projects/{pid}/members", json={"user_id": team["an_id"]})
    assert r.status_code == 201 and len(r.json()["members"]) == 3
    assert host.post(f"{A}/projects/{pid}/members", json={"user_id": team["an_id"]}).status_code == 409
    assert host.delete(f"{A}/projects/{pid}/members/{team['h']['user_id']}").status_code == 409  # owner stays
    assert len(host.delete(f"{A}/projects/{pid}/members/{team['an_id']}").json()["members"]) == 2

    host.patch(f"{A}/projects/{pid}", json={"archived": True})
    lst = host.get(f"{A}/projects").json()
    assert lst["items"] == [] and lst["archived"] == 1 and lst["active"] == 0
    assert [x["project_id"] for x in host.get(f"{A}/projects", params={"archived": True}).json()["items"]] == [pid]
    r = host.post(f"{A}/meetings", files={"file": ("a.wav", b"RIFF", "audio/wav")}, data={"project_id": str(pid)})
    assert r.status_code == 422  # no new meetings in an archived project


@pytest.fixture
def confirmed(app, team):
    """A confirmed meeting in project 'Library app' (members Long, Vy, An); every task assigned to Vy."""
    host, vy = team["host"], team["vy"]
    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [team["vy_id"], team["an_id"]]}).json()["project_id"]
    r = host.post(f"{A}/meetings", files={"file": ("hop.wav", open_wav(), "audio/wav")},
                  data={"title": "Sprint 3", "meeting_date": "2026-11-16", "project_id": str(pid)})
    assert r.status_code == 202, r.text
    mt = r.json()
    assert mt["project"]["name"] == "Library app"
    assert {p["display_name"] for p in mt["participants"]} == {"Long", "Vy", "An"}  # default: the project members
    mid = mt["meeting_id"]
    app.state.jobs.wait_idle()
    assert "speakers_waiting" in kinds(host)
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    assert "review_waiting" in kinds(host)
    ids = [t["task_id"] for t in host.get(f"{A}/meetings/{mid}/tasks").json()["tasks"]]
    for tid in ids:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": {"user_id": team["vy_id"]}})
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 200
    return {**team, "pid": pid, "mid": mid, "ids": ids}


def open_wav():
    from backend.tests.conftest import wav_bytes
    return wav_bytes(6)


def test_task_manager_flag_and_resolve(confirmed):
    host, vy, an = confirmed["host"], confirmed["vy"], confirmed["an"]
    mid, pid, ids = confirmed["mid"], confirmed["pid"], confirmed["ids"]
    n = vy.get(f"{A}/me/notifications").json()
    assert n["unread"] >= 1 and n["items"][0]["kind"] == "tasks_assigned" and n["items"][0]["params"]["count"] == len(ids)

    tm = vy.get(f"{A}/me/tasks").json()
    assert tm["counts"] == {"todo": len(ids), "in_progress": 0, "done": 0, "flagged": 0}
    assert tm["projects"] == [{"project_id": pid, "name": "Library app", "archived": False}]
    first = tm["items"][0]
    assert first["column"] == "todo" and first["project"]["project_id"] == pid and first["meeting"]["title"] == "Sprint 3"
    assert vy.get(f"{A}/me/tasks", params={"project_id": pid + 99}).json()["items"] == []

    t0, t1 = ids[0], ids[1]
    r = vy.patch(f"{A}/me/tasks/{mid}/{t0}", json={"work_status": "done", "progress_note": "  UI done, API next "})
    assert r.status_code == 200 and r.json()["column"] == "done" and r.json()["progress_note"] == "UI done, API next"
    assert "task_done" in kinds(host)

    # flag: column Flagged, status cannot change meanwhile, host notified
    assert vy.post(f"{A}/me/tasks/{mid}/{t1}/flag", json={"reason": "made_up"}).status_code == 422
    assert vy.post(f"{A}/me/tasks/{mid}/{t1}/flag", json={"reason": "not_my_task",
                                                             "suggested_user_id": confirmed["vy_id"]}).status_code == 422
    r = vy.post(f"{A}/me/tasks/{mid}/{t1}/flag", json={"reason": "not_my_task", "note": "An has access",
                                                          "suggested_user_id": confirmed["an_id"]})
    assert r.status_code == 201 and r.json()["column"] == "flagged" and r.json()["flag"]["suggested"]["display_name"] == "An"
    assert vy.post(f"{A}/me/tasks/{mid}/{t1}/flag", json={"reason": "other"}).status_code == 409
    assert vy.patch(f"{A}/me/tasks/{mid}/{t1}", json={"work_status": "done"}).status_code == 409
    assert vy.get(f"{A}/me/tasks").json()["counts"]["flagged"] == 1
    assert "flag_sent" in kinds(host)

    # withdraw gives the task back its own status
    assert vy.delete(f"{A}/me/tasks/{mid}/{t1}/flag").json()["column"] == "todo"
    assert vy.delete(f"{A}/me/tasks/{mid}/{t1}/flag").status_code == 404
    vy.post(f"{A}/me/tasks/{mid}/{t1}/flag", json={"reason": "not_my_task", "suggested_user_id": confirmed["an_id"]})

    # only the host / project owner sees and resolves flags
    assert an.get(f"{A}/flags").json()["items"] == []
    flags = host.get(f"{A}/flags").json()
    assert len(flags["items"]) == 1 and flags["items"][0]["task"]["task_id"] == t1
    fid = flags["items"][0]["flag_id"]
    assert an.post(f"{A}/flags/{fid}/resolve", json={"action": "keep"}).status_code == 404
    assert host.post(f"{A}/flags/{fid}/resolve", json={"action": "reassign"}).status_code == 422
    r = host.post(f"{A}/flags/{fid}/resolve", json={"action": "reassign", "user_id": confirmed["an_id"],
                                                    "reply": "An takes it"})
    assert r.status_code == 200 and r.json()["resolution"] == "reassigned"
    assert r.json()["task"]["assignee"]["user_id"] == confirmed["an_id"] and r.json()["task"]["assignee"]["guest_id"] is None
    assert host.post(f"{A}/flags/{fid}/resolve", json={"action": "keep"}).status_code == 409
    assert [t["task_id"] for t in an.get(f"{A}/me/tasks").json()["items"]] == [t1]
    assert "task_reassigned" in kinds(an) and "flag_resolved" in kinds(vy)
    assert t1 not in [t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]]
    assert host.get(f"{A}/flags").json()["resolved"][0]["resolution"] == "reassigned"

    # edit and remove
    t2 = ids[2]
    vy.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "wrong_deadline"})
    fid = host.get(f"{A}/flags").json()["items"][0]["flag_id"]
    assert host.post(f"{A}/flags/{fid}/resolve", json={"action": "edit", "deadline": "2026-11-20"}).status_code == 422
    r = host.post(f"{A}/flags/{fid}/resolve", json={"action": "edit", "deadline": "2026-11-20T17:00"})
    assert r.status_code == 200 and r.json()["task"]["deadline"] == "2026-11-20T17:00"
    t3 = ids[3] if len(ids) > 3 else None
    if t3:
        vy.post(f"{A}/me/tasks/{mid}/{t3}/flag", json={"reason": "not_a_task"})
        fid = host.get(f"{A}/flags").json()["items"][0]["flag_id"]
        host.post(f"{A}/flags/{fid}/resolve", json={"action": "remove"})
        assert t3 not in [t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]]

    # project overview
    ov = vy.get(f"{A}/projects/{pid}/overview").json()
    assert ov["project"]["stats"]["meetings"] == 1 and ov["project"]["stats"]["done"] == 1
    by = {x["display_name"]: x for x in ov["by_member"]}
    assert by["Vy"]["done"] == 1 and by["An"]["total"] == 1
    assert ov["meetings"][0]["meeting_id"] == mid and ov["summaries"][0]["summary"]
    assert ov["can_resolve_flags"] is False and host.get(f"{A}/projects/{pid}/overview").json()["can_resolve_flags"]
    assert [x["meeting_id"] for x in host.get(f"{A}/meetings", params={"project_id": pid}).json()["items"]] == [mid]

    # bell: mark read
    n = vy.post(f"{A}/me/notifications/read").json()
    assert n["unread"] == 0 and all(x["read"] for x in n["items"])
    one = host.get(f"{A}/me/notifications").json()["items"][0]["notification_id"]
    assert host.post(f"{A}/me/notifications/read", json={"ids": [one]}).json()["items"][0]["read"] is True


def test_attach_and_detach_a_meeting(app, team):
    """PUT /meetings/{id}/project: host only, a project the host is a member of, not archived; null detaches.
    Participants are not added to the project."""
    host, vy, an = team["host"], team["vy"], team["an"]
    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [team["vy_id"]]}).json()["project_id"]
    r = host.post(f"{A}/meetings", files={"file": ("hop.wav", open_wav(), "audio/wav")},
                  data={"title": "Họp lẻ", "meeting_date": "2026-11-16", "participant_ids": str(team["an_id"])})
    mid = r.json()["meeting_id"]
    assert r.json()["project"] is None
    app.state.jobs.wait_idle()

    assert an.put(f"{A}/meetings/{mid}/project", json={"project_id": pid}).status_code == 403   # participant
    assert vy.put(f"{A}/meetings/{mid}/project", json={"project_id": pid}).status_code == 404   # not in the meeting
    assert host.put(f"{A}/meetings/{mid}/project", json={}).status_code == 422                 # project_id required
    vy_pid = vy.post(f"{A}/projects", json={"name": "Vy's"}).json()["project_id"]
    assert host.put(f"{A}/meetings/{mid}/project", json={"project_id": vy_pid}).status_code == 404  # not a member
    assert host.put(f"{A}/meetings/{mid}/project", json={"project_id": 9999}).status_code == 404

    r = host.put(f"{A}/meetings/{mid}/project", json={"project_id": pid})
    assert r.status_code == 200 and r.json()["project"] == {"project_id": pid, "name": "Library app", "archived": False}
    p = host.get(f"{A}/projects/{pid}").json()
    assert p["stats"]["meetings"] == 1 and {x["display_name"] for x in p["members"]} == {"Long", "Vy"}  # An not added
    ov = host.get(f"{A}/projects/{pid}/overview").json()
    assert [x["meeting_id"] for x in ov["meetings"]] == [mid]
    assert [x["meeting_id"] for x in host.get(f"{A}/meetings", params={"project_id": pid}).json()["items"]] == [mid]

    r = host.put(f"{A}/meetings/{mid}/project", json={"project_id": None})
    assert r.status_code == 200 and r.json()["project"] is None
    assert host.get(f"{A}/projects/{pid}").json()["stats"]["meetings"] == 0

    host.patch(f"{A}/projects/{pid}", json={"archived": True})
    r = host.put(f"{A}/meetings/{mid}/project", json={"project_id": pid})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "project_id"

    # attaching gives the project owner flag rights, so the owner must be the caller or have taken part in the meeting
    vy_owned = vy.post(f"{A}/projects", json={"name": "Vy owns", "member_ids": [team["h"]["user_id"]]}).json()["project_id"]
    r = host.put(f"{A}/meetings/{mid}/project", json={"project_id": vy_owned})
    assert r.status_code == 403 and r.json() == {"error": {
        "code": "forbidden", "message": "the project owner must take part in the meeting",
        "details": {"field": "project_id"}}}
    an_owned = an.post(f"{A}/projects", json={"name": "An owns", "member_ids": [team["h"]["user_id"]]}).json()["project_id"]
    r = host.put(f"{A}/meetings/{mid}/project", json={"project_id": an_owned})  # An is a participant
    assert r.status_code == 200 and r.json()["project"]["project_id"] == an_owned
    # the current project again is a no-op, even once it is archived
    an.patch(f"{A}/projects/{an_owned}", json={"archived": True})
    r = host.put(f"{A}/meetings/{mid}/project", json={"project_id": an_owned})
    assert r.status_code == 200 and r.json()["project"]["project_id"] == an_owned


def test_project_stats_count_only_visible_meetings(app, team):
    """stats() uses the same meetings as the overview: a member does not count tasks of meetings they cannot open."""
    host, vy = team["host"], team["vy"]
    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [team["vy_id"]]}).json()["project_id"]
    r = host.post(f"{A}/meetings", files={"file": ("hop.wav", open_wav(), "audio/wav")},
                  data={"title": "Without Vy", "meeting_date": "2026-11-16", "project_id": str(pid),
                        "participant_ids": str(team["an_id"])})
    mid = r.json()["meeting_id"]
    app.state.jobs.wait_idle()
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    for t in host.get(f"{A}/meetings/{mid}/tasks").json()["tasks"]:
        host.patch(f"{A}/meetings/{mid}/tasks/{t['task_id']}", json={"assignee": {"user_id": team["h"]["user_id"]}})
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 200
    assert host.get(f"{A}/projects/{pid}").json()["stats"]["tasks"] > 0
    assert vy.get(f"{A}/projects/{pid}").json()["stats"] == {
        "meetings": 0, "tasks": 0, "done": 0, "open": 0, "flagged": 0, "progress": 0.0, "last_meeting_date": None}
    assert vy.get(f"{A}/projects/{pid}/overview").json()["tasks"] == []


def test_multi_assignee_progress_and_flags(app, team):
    """D17: a task is done only when every assignee (guest rows too) is done; by_member counts each person's own
    part; two assignees can flag one task; reassign replaces only the flagger; remove resolves every flag."""
    host, vy, an = team["host"], team["vy"], team["an"]
    vy_id, an_id, host_id = team["vy_id"], team["an_id"], team["h"]["user_id"]
    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [vy_id, an_id]}).json()["project_id"]
    r = host.post(f"{A}/meetings", files={"file": ("hop.wav", open_wav(), "audio/wav")},
                  data={"title": "Sprint 4", "meeting_date": "2026-11-18", "project_id": str(pid),
                        "guest_names": ["Cô Hoa"]})
    mid, gid = r.json()["meeting_id"], r.json()["guests"][0]["guest_id"]
    app.state.jobs.wait_idle()
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    ids = [t["task_id"] for t in host.get(f"{A}/meetings/{mid}/tasks").json()["tasks"]]
    t0, t1, t2 = ids[:3]
    url = f"{A}/meetings/{mid}/tasks"
    host.patch(f"{url}/{t0}", json={"assignees": [{"user_id": vy_id}, {"user_id": an_id}, {"guest_id": gid}]})
    host.patch(f"{url}/{t1}", json={"assignees": [{"user_id": vy_id}, {"user_id": an_id}]})
    host.patch(f"{url}/{t2}", json={"assignees": [{"user_id": vy_id}, {"user_id": an_id}]})
    for tid in ids[3:]:
        host.patch(f"{url}/{tid}", json={"status": "rejected"})
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 200

    def stats():
        return host.get(f"{A}/projects/{pid}").json()["stats"]

    assert stats()["tasks"] == 3 and stats()["done"] == 0
    vy.patch(f"{A}/me/tasks/{mid}/{t0}", json={"work_status": "done"})
    an.patch(f"{A}/me/tasks/{mid}/{t0}", json={"work_status": "done"})
    ov = host.get(f"{A}/projects/{pid}/overview").json()
    assert stats()["done"] == 0  # the guest's part is still todo
    assert next(t for t in ov["tasks"] if t["task_id"] == t0)["column"] == "in_progress"
    assert host.patch(f"{url}/{t0}/assignees/guest/{gid}", json={"work_status": "done"}).status_code == 200
    st = stats()
    assert st["done"] == 1 and st["open"] == 2 and st["progress"] == round(1 / 3, 3)
    vy.patch(f"{A}/me/tasks/{mid}/{t1}", json={"work_status": "done"})  # only Vy's part of t1
    by = {x["display_name"]: x for x in host.get(f"{A}/projects/{pid}/overview").json()["by_member"]}
    assert (by["Vy"]["total"], by["Vy"]["done"], by["Vy"]["open"]) == (3, 2, 1)
    assert (by["An"]["total"], by["An"]["done"], by["An"]["open"]) == (3, 1, 2)
    assert by["Long"]["total"] == 0

    # two flags on one task (one per person); each blocks only its own flagger
    assert vy.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "not_my_task",
                                                          "suggested_user_id": host_id}).status_code == 201
    assert vy.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "other"}).status_code == 409
    assert an.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "wrong_deadline"}).status_code == 201
    assert vy.patch(f"{A}/me/tasks/{mid}/{t2}", json={"work_status": "done"}).status_code == 409
    an.delete(f"{A}/me/tasks/{mid}/{t2}/flag")
    assert an.patch(f"{A}/me/tasks/{mid}/{t2}", json={"work_status": "in_progress"}).status_code == 200
    an.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "wrong_deadline"})
    st = stats()
    assert st["flagged"] == 1 and st["done"] == 1 and st["open"] == 1
    flags = host.get(f"{A}/flags").json()["items"]
    assert len(flags) == 2 and {f["task"]["task_id"] for f in flags} == {t2}
    assert all(len(f["task"]["flags"]) == 2 and f["task"]["flag"]["flag_id"] == f["flag_id"] for f in flags)
    vy_flag = next(f for f in flags if f["by"]["user_id"] == vy_id)
    an_flag = next(f for f in flags if f["by"]["user_id"] == an_id)
    assert an_flag["task"]["work_status"] == "in_progress" and vy_flag["task"]["work_status"] == "todo"
    # a co-assignee sees that Vy flagged, but not Vy's suggestion / note (those are for the host)
    assert vy_flag["suggested"]["user_id"] == host_id
    seen = next(t for t in an.get(f"{A}/me/tasks").json()["items"] if t["task_id"] == t2)["flags"]
    other = next(f for f in seen if f["by"]["user_id"] == vy_id)
    assert other["reason"] == "not_my_task" and other["suggested"] is None and other["note"] is None

    # reassign Vy's flag: Long replaces only Vy's row; An keeps hers (status and flag)
    assert host.post(f"{A}/flags/{vy_flag['flag_id']}/resolve",
                     json={"action": "reassign", "user_id": vy_id}).status_code == 422  # the flagger
    r = host.post(f"{A}/flags/{vy_flag['flag_id']}/resolve", json={"action": "reassign", "user_id": host_id})
    assert r.status_code == 200
    rows = [(a["user_id"], a["work_status"]) for a in r.json()["task"]["assignees"]]
    assert rows == [(host_id, "todo"), (an_id, "in_progress")]
    assert t2 not in [t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]]
    assert [t["column"] for t in an.get(f"{A}/me/tasks").json()["items"] if t["task_id"] == t2] == ["flagged"]

    # reassigning to someone already on the task just removes the flagger
    vy.post(f"{A}/me/tasks/{mid}/{t1}/flag", json={"reason": "not_my_task"})
    fid = next(f["flag_id"] for f in host.get(f"{A}/flags").json()["items"] if f["task"]["task_id"] == t1)
    r = host.post(f"{A}/flags/{fid}/resolve", json={"action": "reassign", "user_id": an_id})
    assert [a["user_id"] for a in r.json()["task"]["assignees"]] == [an_id]
    assert "task_reassigned" not in [n["kind"] for n in an.get(f"{A}/me/notifications").json()["items"]]

    # edit resets only the flagger's part; remove rejects the task and closes every flag on it
    an_fid = next(f["flag_id"] for f in host.get(f"{A}/flags").json()["items"] if f["task"]["task_id"] == t2)
    host.patch(f"{A}/me/tasks/{mid}/{t2}", json={"work_status": "in_progress"})
    r = host.post(f"{A}/flags/{an_fid}/resolve", json={"action": "edit", "deadline": "2026-11-30T17:00"})
    assert [(a["user_id"], a["work_status"]) for a in r.json()["task"]["assignees"]] == \
        [(host_id, "in_progress"), (an_id, "todo")]
    an.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "not_a_task"})
    host.post(f"{A}/me/tasks/{mid}/{t2}/flag", json={"reason": "other"})  # Long is an assignee of t2 now
    open_t2 = [f for f in host.get(f"{A}/flags").json()["items"] if f["task"]["task_id"] == t2]
    assert len(open_t2) == 2
    r = host.post(f"{A}/flags/{open_t2[0]['flag_id']}/resolve", json={"action": "remove"})
    assert r.status_code == 200 and r.json()["task"]["status"] == "rejected"
    assert [f for f in host.get(f"{A}/flags").json()["items"] if f["task"]["task_id"] == t2] == []
    assert stats()["tasks"] == 2

    # edit changes the whole task: the other account assignees are told (task_edited), the flagger gets flag_resolved
    vy.post(f"{A}/me/tasks/{mid}/{t0}/flag", json={"reason": "wrong_deadline"})
    fid = next(f["flag_id"] for f in host.get(f"{A}/flags").json()["items"] if f["task"]["task_id"] == t0)
    assert host.post(f"{A}/flags/{fid}/resolve", json={"action": "edit", "title": "New title"}).status_code == 200
    kinds = lambda c: [n["kind"] for n in c.get(f"{A}/me/notifications").json()["items"]]  # noqa: E731
    assert "task_edited" in kinds(an) and "task_edited" not in kinds(vy) and "flag_resolved" in kinds(vy)


def test_new_meeting_in_a_project_needs_the_owner(team):
    """Same rule as attaching later (PUT /meetings/{id}/project): a member who leaves the owner out of a new project
    meeting gets 403, because the owner would see and resolve its flags without being able to open the meeting."""
    host, vy = team["host"], team["vy"]
    pid = host.post(f"{A}/projects", json={"name": "Library app", "member_ids": [team["vy_id"], team["an_id"]]}).json()["project_id"]
    r = vy.post(f"{A}/meetings", files={"file": ("hop.wav", open_wav(), "audio/wav")},
                data={"meeting_date": "2026-11-16", "project_id": str(pid), "participant_ids": str(team["an_id"])})
    assert r.status_code == 403, r.text
    assert r.json()["error"]["details"]["field"] == "project_id"
    r = vy.post(f"{A}/meetings", files={"file": ("hop.wav", open_wav(), "audio/wav")},
                data={"meeting_date": "2026-11-16", "project_id": str(pid), "participant_ids": str(team["h"]["user_id"])})
    assert r.status_code == 202, r.text
