// In-memory mock of docs/openapi.yaml for VITE_MOCK=1 (frontend without backend), seeded from data/samples.
import { http, HttpResponse, delay } from "msw";
import transcript001 from "../../../data/samples/meetingone_demo_001.transcript.json";
import tasks001 from "../../../data/samples/meetingone_demo_001.tasks.json";
import type { Meeting, Task, Transcript, User } from "@/api/types";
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

const tr = structuredClone(transcript001) as Transcript;
const userByName = (n: string | null) => users.find((u) => u.display_name === n) ?? null;
const brief = (u: MockUser) => ({ user_id: u.user_id, display_name: u.display_name, full_name: u.full_name, email: u.email, has_voice_sample: u.has_voice_sample });
const seg = (id: string) => tr.segments.find((s) => s.segment_id === id)!;
const tasks: Task[] = (tasks001 as any).tasks.map((t: any, i: number) => ({
  ...t,
  assignee: { ...t.assignee, user_id: userByName(t.assignee.display_name)?.user_id ?? null },
  evidence: t.evidence.map((e: any) => ({ ...e, start_ms: seg(e.segment_id).start_ms, end_ms: seg(e.segment_id).end_ms, speaker_id: seg(e.segment_id).speaker_id, text: seg(e.segment_id).text })),
  status: i < 3 ? "approved" : "draft",
  source: "ai",
  work_status: null,
  updated_at: now(),
}));

function meeting(): Meeting {
  const host = users[4];
  return {
    meeting_id: tr.meeting_id, title: "Họp chốt hướng MeetingOne (mock)", meeting_date: tr.meeting_date, status: "done",
    review_state: "in_review", progress: 100, status_message: null, error: null, host: brief(host),
    participants: users.map((u) => ({ ...brief(u), role: u === host ? "host" : "member" })),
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
  http.get(`${A}/meetings/:id`, () => HttpResponse.json(meeting())),
  http.get(`${A}/meetings/:id/status`, () => HttpResponse.json({ meeting_id: tr.meeting_id, status: "done", review_state: "in_review", progress: 100, stage_progress: 100, error: null, updated_at: now() })),
  http.get(`${A}/meetings/:id/transcript`, () => HttpResponse.json(tr)),
  http.get(`${A}/meetings/:id/summary`, () => HttpResponse.json({ meeting_id: tr.meeting_id, summary: "Nhóm chốt hướng làm MeetingOne (dữ liệu mock)." })),
  http.get(`${A}/meetings/:id/export.md`, () => new HttpResponse(
    `# Biên bản họp: ${tr.meeting_id}\n\n> ⚠️ BẢN NHÁP AI (dữ liệu mock)\n\n## 1. Biên bản\n\nNhóm chốt hướng làm MeetingOne (dữ liệu mock).\n`,
    { headers: { "Content-Type": "text/markdown; charset=utf-8", "Content-Disposition": `attachment; filename="bien-ban-${tr.meeting_id}.md"` } })),
  http.get(`${A}/meetings/:id/speakers`, () => HttpResponse.json({ speakers: tr.speakers.map((s) => ({ ...s, user_id: userByName(s.display_name)?.user_id ?? null, named_by: "voice_profile", match_score: 0.8, talk_time_ms: 10000, n_segments: 2, sample_segment: tr.segments.find((g) => g.speaker_id === s.speaker_id) })) })),
  http.get(`${A}/meetings/:id/tasks`, async () => { await delay(150); return HttpResponse.json({ ...(tasks001 as any), tasks }); }),
  http.patch(`${A}/meetings/:id/tasks/:taskId`, async ({ params, request }) => {
    const t = tasks.find((x) => x.task_id === params.taskId);
    if (!t) return err(404, "not_found", "task not found");
    const b = (await request.json()) as any;
    if (b.assignee !== undefined) { const u = users.find((x) => x.user_id === b.assignee?.user_id); t.assignee = { speaker_id: null, display_name: u?.display_name ?? null, user_id: u?.user_id ?? null }; delete b.assignee; }
    Object.assign(t, b, { updated_at: now() });
    return HttpResponse.json(t);
  }),
  http.get(`${A}/me/tasks`, () => {
    const items = tasks.filter((t) => t.assignee.user_id === me?.user_id && t.status === "approved").map((t) => ({
      ...t, work_status: t.work_status ?? "todo", column: t.work_status ?? "todo", flag: null, project: null, progress_note: null,
      meeting: { meeting_id: tr.meeting_id, title: meeting().title, meeting_date: tr.meeting_date, host: null },
    }));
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
