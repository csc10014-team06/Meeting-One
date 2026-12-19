import { minutesBetween, nowVN } from "@/api/plans";
import type { MeetingPlan, MeetingPlanCreate, UserBrief } from "@/api/types";
import { t } from "@/i18n";

/** What the schedule form holds. `date` is YYYY-MM-DD, `start` / `end` are HH:MM (local Vietnam time). */
export type PlanDraft = {
  title: string; project: string; date: string; start: string; end: string;
  people: UserBrief[]; agenda: string; meet: string;
};

export type PlanErrors = Partial<Record<"title" | "when" | "people" | "meet", string>>;

export const emptyDraft = (): PlanDraft => ({ title: "", project: "", date: "", start: "", end: "", people: [], agenda: "", meet: "" });

export function draftFromPlan(p: MeetingPlan): PlanDraft {
  return {
    title: p.title, project: p.project ? String(p.project.project_id) : "", date: p.starts_at.slice(0, 10),
    start: p.starts_at.slice(11, 16), end: p.ends_at.slice(11, 16), people: p.attendees.filter((a) => a.user_id !== p.organizer?.user_id),
    agenda: p.agenda ?? "", meet: p.meet_state === "manual" ? p.meet_url ?? "" : "",
  };
}

const MEET = /^https:\/\/meet\.google\.com\/\S+$/;

/** The same rules the server checks (backend/api/plans.py), so the user sees them before saving. */
export function validateDraft(d: PlanDraft, now = nowVN()): PlanErrors {
  const e: PlanErrors = {};
  if (!d.title.trim()) e.title = t.plans.errTitle;
  if (!d.date || !d.start || !d.end) e.when = t.plans.errWhen;
  else {
    const s = `${d.date}T${d.start}`, en = `${d.date}T${d.end}`;
    if (s <= now) e.when = t.plans.errPast;
    else if (en <= s) e.when = t.plans.errOrder;
    else if (minutesBetween(s, en) > 8 * 60) e.when = t.plans.errLong;
  }
  if (!d.people.length) e.people = t.plans.errPeople;
  if (d.meet.trim() && !MEET.test(d.meet.trim())) e.meet = t.plans.errMeet;
  return e;
}

export function draftToBody(d: PlanDraft): MeetingPlanCreate {
  return {
    title: d.title.trim(), agenda: d.agenda.trim() || null, project_id: d.project ? Number(d.project) : null,
    starts_at: `${d.date}T${d.start}`, ends_at: `${d.date}T${d.end}`, attendee_ids: d.people.map((p) => p.user_id),
    meet_url: d.meet.trim() || null,
  };
}

/** Server 422 `details.field` -> the form field that shows it. */
export function serverField(field: unknown): keyof PlanErrors | null {
  if (field === "title") return "title";
  if (field === "starts_at" || field === "ends_at") return "when";
  if (field === "attendee_ids") return "people";
  if (field === "meet_url") return "meet";
  return null;
}
