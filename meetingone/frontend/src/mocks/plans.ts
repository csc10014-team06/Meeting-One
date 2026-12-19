// MSW mock of /meeting-plans (VITE_MOCK=1), following docs/openapi.yaml MeetingPlan. In memory, no e-mail, no Meet.
import { http, HttpResponse } from "msw";
import type { MeetingPlan, MeetingPlanCreate, MeetingPlanUpdate, UserBrief } from "@/api/types";
import { nowVN, planPhase } from "@/api/plans";

const A = "/api/v1";
const err = (status: number, code: string, message: string, details = {}) =>
  HttpResponse.json({ error: { code, message, details } }, { status });
const iso = () => new Date().toISOString();

/** `me` and `users` come from handlers.ts (the signed-in mock user and the mock accounts). */
export function planHandlers(ctx: { me: () => UserBrief | null; users: () => UserBrief[] }) {
  const plans: (Omit<MeetingPlan, "my_role">)[] = [];
  let next = 1;
  const view = (p: Omit<MeetingPlan, "my_role">): MeetingPlan => {
    const me = ctx.me();
    const role = p.organizer?.user_id === me?.user_id ? "organizer" : p.attendees.some((a) => a.user_id === me?.user_id) ? "attendee" : "member";
    return { ...p, my_role: role };
  };
  const people = (ids: number[]) => ctx.users().filter((u) => ids.includes(u.user_id));
  const check = (b: { starts_at?: string; ends_at?: string; meet_url?: string | null }) => {
    if (b.starts_at && b.starts_at <= nowVN()) return err(422, "invalid", "meeting must start in the future", { field: "starts_at" });
    if (b.starts_at && b.ends_at && b.ends_at <= b.starts_at) return err(422, "invalid", "ends_at must be after starts_at", { field: "ends_at" });
    if (b.meet_url && !/^https:\/\/meet\.google\.com\//.test(b.meet_url)) return err(422, "invalid", "meet_url must be a valid https://meet.google.com/ link", { field: "meet_url" });
    return null;
  };
  return [
    http.get(`${A}/meeting-plans`, ({ request }) => {
      const q = new URL(request.url).searchParams;
      const from = q.get("from"), to = q.get("to"), pid = q.get("project_id");
      const items = plans
        .filter((p) => q.get("include_cancelled") === "true" || p.status === "planned")
        .filter((p) => (from ? p.starts_at >= `${from}T00:00` : p.starts_at >= nowVN()))
        .filter((p) => !to || p.starts_at <= `${to}T23:59`)
        .filter((p) => !pid || p.project?.project_id === Number(pid))
        .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
        .map(view);
      return HttpResponse.json({ items });
    }),
    http.get(`${A}/meeting-plans/:id`, ({ params }) => {
      const p = plans.find((x) => x.plan_id === Number(params.id));
      return p ? HttpResponse.json(view(p)) : err(404, "not_found", "meeting plan not found");
    }),
    http.post(`${A}/meeting-plans`, async ({ request }) => {
      const me = ctx.me();
      if (!me) return err(401, "unauthenticated", "sign in first");
      const b = (await request.json()) as MeetingPlanCreate;
      const bad = check(b);
      if (bad) return bad;
      const ids = (b.attendee_ids ?? []).filter((id) => id !== me.user_id);
      if (!ids.length) return err(422, "invalid", "a meeting must have 1 to 50 attendees", { field: "attendee_ids" });
      const p = {
        plan_id: next++, title: b.title.trim(), agenda: b.agenda?.trim() || null, project: null, organizer: me,
        starts_at: b.starts_at, ends_at: b.ends_at, status: "planned" as const, meet_url: b.meet_url || null,
        meet_state: (b.meet_url ? "manual" : "none") as MeetingPlan["meet_state"], meet_error: null, meeting_id: null,
        attendees: people(ids), created_at: iso(), updated_at: iso(),
      };
      plans.push(p);
      return HttpResponse.json(view(p), { status: 201 });
    }),
    http.patch(`${A}/meeting-plans/:id`, async ({ params, request }) => {
      const p = plans.find((x) => x.plan_id === Number(params.id));
      if (!p) return err(404, "not_found", "meeting plan not found");
      if (p.organizer?.user_id !== ctx.me()?.user_id) return err(403, "forbidden", "only the organizer can do this");
      if (planPhase(p) !== "upcoming") return err(409, "conflict", p.status === "cancelled" ? "the meeting plan is cancelled" : "the meeting has already started");
      const b = (await request.json()) as MeetingPlanUpdate;
      const bad = check({ starts_at: b.starts_at ?? p.starts_at, ends_at: b.ends_at ?? p.ends_at, meet_url: b.meet_url });
      if (bad) return bad;
      Object.assign(p, {
        ...(b.title !== undefined && { title: b.title }), ...(b.agenda !== undefined && { agenda: b.agenda || null }),
        ...(b.starts_at && { starts_at: b.starts_at }), ...(b.ends_at && { ends_at: b.ends_at }),
        ...(b.attendee_ids && { attendees: people(b.attendee_ids) }),
        ...(b.meet_url !== undefined && { meet_url: b.meet_url || null, meet_state: b.meet_url ? "manual" : "none" }),
        updated_at: iso(),
      });
      return HttpResponse.json(view(p));
    }),
    http.post(`${A}/meeting-plans/:id/cancel`, ({ params }) => {
      const p = plans.find((x) => x.plan_id === Number(params.id));
      if (!p) return err(404, "not_found", "meeting plan not found");
      if (planPhase(p) !== "upcoming") return err(409, "conflict", "the meeting has already started");
      p.status = "cancelled";
      return HttpResponse.json(view(p));
    }),
    http.post(`${A}/meeting-plans/:id/meet-link`, () => err(503, "meet_failed", "Google Meet is not configured")),
  ];
}
