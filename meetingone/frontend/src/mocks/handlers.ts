// In-memory mock of docs/openapi.yaml for VITE_MOCK=1 (frontend without backend), seeded from data/samples.
import { http, HttpResponse, delay } from "msw";
import transcript001 from "../../../data/samples/meetingone_demo_001.transcript.json";
import tasks001 from "../../../data/samples/meetingone_demo_001.tasks.json";
import type { Guest, Meeting, ProjectBrief, Task, TaskAssignee, Transcript, User, WorkStatus } from "@/api/types";
// v0.3 contract: each feature owns its own mock file; this file only spreads them in.
import { askHandlers } from "./ask";
import { searchHandlers } from "./search";

const A = "/api/v1";
const now = () => new Date().toISOString();
const err = (status: number, code: string, message: string, details = {}) =>
  HttpResponse.json({ error: { code, message, details } }, { status });

type MockUser = User & { password: string };
const users: MockUser[] = (transcript001 as Transcript).speakers.map((s, i) => ({
  user_id: i + 1,
  email: `user${i + 1}@meetingone.test`,
  full_name: `${s.display_name} (mock)`,
  display_name: s.display_name ?? `User ${i + 1}`,
  nicknames: [],
  has_voice_sample: i % 2 === 0,
  created_at: now(),
  password: "matkhau-123",
}));
let me: MockUser | null = null;
// guests (D16: a name only, no account) and the meeting's project, changed by the guest / project endpoints
const guests: Guest[] = [];
let nextGuest = 1;
let project: ProjectBrief | null = null;
const clean = (x: string) => x.normalize("NFC").trim().replace(/\s+/g, " ");
const fold = (x: string) => clean(x).toLocaleLowerCase();
const badName = (x: string) => !x || x.length > 60 || /[\p{Cc}\p{Cf}]/u.test(x) || !/[\p{L}\p{N}]/u.test(x);
const nameTaken = (x: string, others: string[]) => [...users.map((u) => u.display_name), ...others].some((n) => fold(n) === fold(x));

const tr = structuredClone(transcript001) as Transcript;
const userByName = (n: string | null) => users.find((u) => u.display_name === n) ?? null;
const brief = (u: MockUser) => ({ user_id: u.user_id, display_name: u.display_name, full_name: u.full_name, email: u.email, has_voice_sample: u.has_voice_sample });
const seg = (id: string) => tr.segments.find((s) => s.segment_id === id)!;
const row = (x: Partial<TaskAssignee>): TaskAssignee =>
  ({ speaker_id: null, display_name: null, user_id: null, guest_id: null, work_status: null, progress_note: null, ...x });
const tasks: Task[] = (tasks001 as any).tasks.map((t: any, i: number) => ({
  ...t,
  assignee: { ...t.assignee, user_id: userByName(t.assignee.display_name)?.user_id ?? null, guest_id: null },
  // D17: the AI gives 0 or 1 person; a name with no account stays unresolved (both ids null)
  assignees: t.assignee.display_name || t.assignee.speaker_id
    ? [row({ speaker_id: t.assignee.speaker_id, display_name: t.assignee.display_name, user_id: userByName(t.assignee.display_name)?.user_id ?? null })]
    : [],
  evidence: t.evidence.map((e: any) => ({ ...e, start_ms: seg(e.segment_id).start_ms, end_ms: seg(e.segment_id).end_ms, speaker_id: seg(e.segment_id).speaker_id, text: seg(e.segment_id).text })),
  status: i < 3 ? "approved" : "draft",
  source: "ai",
  work_status: null,
  updated_at: now(),
}));

/** Task status computed from every person's own status (D17). */
const taskWork = (rows: TaskAssignee[]): WorkStatus | null => {
  const st = rows.map((r) => r.work_status);
  if (!st.length || st.some((x) => x === null)) return null;
  return st.every((x) => x === "done") ? "done" : st.some((x) => x === "in_progress" || x === "done") ? "in_progress" : "todo";
};

function meeting(): Meeting {
  const host = users[4];
  return {
    meeting_id: tr.meeting_id, title: "Họp chốt hướng MeetingOne (mock)", meeting_date: tr.meeting_date, status: "done",
    review_state: "in_review", progress: 100, status_message: null, error: null, host: brief(host),
    participants: users.map((u) => ({ ...brief(u), role: u === host ? "host" : "member" })), guests: [...guests], project,
    my_role: me?.user_id === host.user_id ? "host" : "member", audio: tr.audio, has_playback: false,
    task_counts: { total: tasks.length, draft: tasks.filter((t) => t.status === "draft").length, approved: tasks.filter((t) => t.status === "approved").length, rejected: tasks.filter((t) => t.status === "rejected").length },
    is_demo: true, created_at: now(), updated_at: now(), confirmed_at: null,
  };
}

const pub = (u: MockUser): User => { const { password, ...rest } = u; void password; return rest; };

export const handlers = [
  http.get(`${A}/health`, () => HttpResponse.json({ ok: true, pipeline: "mock" })),
  http.post(`${A}/auth/login`, async ({ request }) => {
    const b = (await request.json()) as { email: string; password: string };
    const u = users.find((x) => x.email === b.email.toLowerCase() && x.password === b.password);
    if (!u) return err(401, "unauthenticated", "wrong email or password");
    me = u;
    return HttpResponse.json(pub(u));
  }),
  http.post(`${A}/auth/signup`, async ({ request }) => {
    const b = (await request.json()) as any;
    if (users.some((x) => x.email === b.email.toLowerCase())) return err(409, "conflict", "email is already used", { field: "email" });
    const u: MockUser = { user_id: users.length + 1, email: b.email.toLowerCase(), full_name: b.full_name, display_name: b.display_name, nicknames: b.nicknames ?? [], has_voice_sample: false, created_at: now(), password: b.password };
    users.push(u);
    me = u;
    return HttpResponse.json(pub(u), { status: 201 });
  }),
  http.post(`${A}/auth/logout`, () => { me = null; return new HttpResponse(null, { status: 204 }); }),
  http.get(`${A}/me`, () => (me ? HttpResponse.json(pub(me)) : err(401, "unauthenticated", "sign in first"))),
  http.patch(`${A}/me`, async ({ request }) => {
    if (!me) return err(401, "unauthenticated", "sign in first");
    Object.assign(me, await request.json());
    return HttpResponse.json(pub(me));
  }),
  http.get(`${A}/users`, ({ request }) => {
    const q = (new URL(request.url).searchParams.get("q") ?? "").toLowerCase();
    return HttpResponse.json({ items: users.filter((u) => !q || u.display_name.toLowerCase().includes(q) || u.email.includes(q)).map(brief) });
  }),
  http.get(`${A}/meetings`, () => HttpResponse.json({ items: me ? [meeting()] : [], total: me ? 1 : 0, limit: 20, offset: 0 })),
  // upload: the mock keeps its one sample meeting and only takes the guests (D16) from the form
  http.post(`${A}/meetings`, async ({ request }) => {
    const names = (await request.formData()).getAll("guest_names").map((x) => clean(String(x)));
    if (names.length > 20) return err(422, "invalid_request", "at most 20 guests", { field: "guest_names" });
    const kept: string[] = [];
    for (const name of names) {
      if (badName(name)) return err(422, "invalid_request", "invalid guest name", { field: "guest_names" });
      if (nameTaken(name, kept)) return err(422, "invalid_request", "this name is already used in the meeting", { field: "guest_names", name });
      kept.push(name);
    }
    guests.splice(0, guests.length, ...kept.map((display_name) => ({ guest_id: nextGuest++, display_name })));
    return HttpResponse.json(meeting(), { status: 201 });
  }),
  http.get(`${A}/meetings/:id`, () => HttpResponse.json(meeting())),
  http.get(`${A}/meetings/:id/status`, () => HttpResponse.json({ meeting_id: tr.meeting_id, status: "done", review_state: "in_review", progress: 100, stage_progress: 100, error: null, updated_at: now() })),
  http.get(`${A}/meetings/:id/transcript`, () => HttpResponse.json(tr)),
  http.get(`${A}/meetings/:id/summary`, () => HttpResponse.json({ meeting_id: tr.meeting_id, summary: "Nhóm chốt hướng làm MeetingOne (dữ liệu mock)." })),
  http.get(`${A}/meetings/:id/export.md`, () => new HttpResponse(
    `# Biên bản họp: ${tr.meeting_id}\n\n> ⚠️ BẢN NHÁP AI (dữ liệu mock)\n\n## Tóm tắt\n\n- Nhóm chốt hướng làm MeetingOne (dữ liệu mock).\n\n## Phân công công việc\n\n*Dữ liệu mock.*\n`,
    { headers: { "Content-Type": "text/markdown; charset=utf-8", "Content-Disposition": `attachment; filename="bien-ban-${tr.meeting_id}.md"` } })),
  http.get(`${A}/meetings/:id/speakers`, () => HttpResponse.json({ speakers: tr.speakers.map((s) => ({ ...s, user_id: userByName(s.display_name)?.user_id ?? null, guest_id: null, named_by: "voice_profile", match_score: 0.8, talk_time_ms: 10000, n_segments: 2, sample_segment: tr.segments.find((g) => g.speaker_id === s.speaker_id) })) })),
  http.get(`${A}/meetings/:id/tasks`, async () => { await delay(150); return HttpResponse.json({ ...(tasks001 as any), tasks }); }),
  http.patch(`${A}/meetings/:id/tasks/:taskId`, async ({ params, request }) => {
    const t = tasks.find((x) => x.task_id === params.taskId);
    if (!t) return err(404, "not_found", "task not found");
    const b = (await request.json()) as any;
    if (b.assignee !== undefined && b.assignees !== undefined) return err(422, "invalid_request", "give assignees or assignee, not both", { field: "assignees" });
    if (b.assignee !== undefined) b.assignees = b.assignee && (b.assignee.user_id || b.assignee.guest_id) ? [b.assignee] : [];
    if (b.assignees !== undefined) {
      // D17: the list replaces the old one, in order; [] = nobody
      const list = b.assignees as { user_id?: number | null; guest_id?: number | null }[];
      if (list.length > 30) return err(422, "invalid_request", "at most 30 assignees", { field: "assignees" });
      const rows: TaskAssignee[] = [];
      for (const a of list) {
        if (!!a.user_id === !!a.guest_id) return err(422, "invalid_request", "each assignee is either a user_id or a guest_id", { field: "assignees" });
        const u = users.find((x) => x.user_id === a.user_id);
        const g = guests.find((x) => x.guest_id === a.guest_id);
        if (!u && !g) return err(422, "invalid_request", "an assignee must be a participant or a guest of the meeting", { field: "assignees" });
        if (rows.some((r) => (u && r.user_id === u.user_id) || (g && r.guest_id === g.guest_id)))
          return err(422, "invalid_request", "the same person is listed twice", { field: "assignees" });
        rows.push(row({ display_name: u?.display_name ?? g!.display_name, user_id: u?.user_id ?? null, guest_id: g?.guest_id ?? null }));
      }
      t.assignees = rows;
      t.assignee = rows[0] ? { speaker_id: rows[0].speaker_id, display_name: rows[0].display_name, user_id: rows[0].user_id, guest_id: rows[0].guest_id }
        : { speaker_id: null, display_name: null, user_id: null, guest_id: null };
      delete b.assignee;
      delete b.assignees;
    }
    Object.assign(t, b, { updated_at: now() });
    return HttpResponse.json(t);
  }),
  // D17: the host sets a guest's part of a task (only after confirm; the mock meeting stays in review, so this is for
  // component work and checks the shape only)
  http.patch(`${A}/meetings/:id/tasks/:taskId/assignees/guest/:guestId`, async ({ params, request }) => {
    const t = tasks.find((x) => x.task_id === params.taskId);
    if (!t) return err(404, "not_found", "task not found");
    const r = t.assignees.find((a) => a.guest_id === Number(params.guestId));
    if (!r) return err(404, "not_found", "the guest is not an assignee of this task");
    const b = (await request.json()) as { work_status?: WorkStatus; progress_note?: string | null };
    if (b.work_status === undefined && b.progress_note === undefined) return err(422, "invalid_request", "nothing to change");
    if (b.work_status !== undefined) r.work_status = b.work_status;
    if (b.progress_note !== undefined) r.progress_note = b.progress_note;
    t.work_status = taskWork(t.assignees);
    return HttpResponse.json(t);
  }),
  http.post(`${A}/meetings/:id/guests`, async ({ request }) => {
    const name = clean(((await request.json()) as { display_name: string }).display_name);
    if (badName(name)) return err(422, "invalid_request", "invalid guest name", { field: "display_name" });
    if (guests.length >= 20) return err(422, "invalid_request", "at most 20 guests", { field: "display_name" });
    if (nameTaken(name, guests.map((g) => g.display_name)))
      return err(422, "invalid_request", "this name is already used in the meeting", { field: "display_name", name });
    guests.push({ guest_id: nextGuest++, display_name: name });
    return HttpResponse.json(meeting(), { status: 201 });
  }),
  http.delete(`${A}/meetings/:id/guests/:guestId`, ({ params }) => {
    const gid = Number(params.guestId);
    const used = tasks.filter((t) => t.assignees.some((a) => a.guest_id === gid)).map((t) => t.task_id);
    if (used.length) return err(409, "conflict", "the guest still has tasks", { task_ids: used, speaker_ids: [] });
    const i = guests.findIndex((g) => g.guest_id === gid);
    if (i < 0) return err(404, "not_found", "guest not found");
    guests.splice(i, 1);
    return new HttpResponse(null, { status: 204 });
  }),
  http.put(`${A}/meetings/:id/project`, async ({ request }) => {
    const pid = ((await request.json()) as { project_id: number | null }).project_id;
    // projects are not mocked (GET /projects is empty), so only detaching works here
    if (pid !== null) return err(404, "not_found", "project not found");
    project = null;
    return HttpResponse.json(meeting());
  }),
  http.get(`${A}/me/tasks`, () => {
    const items = tasks.filter((t) => t.assignees.some((a) => a.user_id === me?.user_id) && t.status === "approved").map((t) => {
      const mine = t.assignees.find((a) => a.user_id === me?.user_id)!;
      return {
        ...t, work_status: mine.work_status ?? "todo", column: mine.work_status ?? "todo", flag: null, flags: [], project: null, progress_note: mine.progress_note,
        meeting: { meeting_id: tr.meeting_id, title: meeting().title, meeting_date: tr.meeting_date, host: null },
      };
    });
    const counts = { todo: 0, in_progress: 0, done: 0, flagged: 0 } as Record<string, number>;
    items.forEach((x) => { counts[x.column] += 1; });
    return HttpResponse.json({ items, counts, projects: [] });
  }),
  // projects, flags and the bell are not mocked in detail: empty lists keep VITE_MOCK screens working
  http.get(`${A}/projects`, () => HttpResponse.json({ items: [], active: 0, archived: 0 })),
  http.get(`${A}/flags`, () => HttpResponse.json({ items: [], resolved: [], projects: [] })),
  http.get(`${A}/me/notifications`, () => HttpResponse.json({ items: [], unread: 0 })),
  http.get(`${A}/me/voice-sample`, () => (me?.has_voice_sample ? HttpResponse.json({ sample_id: 1, duration_ms: 31000, consent_at: now(), created_at: now() }) : err(404, "not_found", "no voice sample"))),
  ...searchHandlers,
  ...askHandlers,
];
