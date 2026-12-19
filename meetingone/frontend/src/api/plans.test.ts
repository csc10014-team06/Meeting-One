import { canEditPlan, minutesBetween, nowVN, planPhase, splitMinutes } from "./plans";
import type { MeetingPlan } from "./types";

const plan = (x: Partial<MeetingPlan>): MeetingPlan => ({
  plan_id: 1, title: "P", agenda: null, project: null, organizer: null, starts_at: "2026-12-18T10:00", ends_at: "2026-12-18T11:00",
  status: "planned", meet_url: null, meet_state: "none", meet_error: null, meeting_id: null, attendees: [], my_role: "organizer",
  created_at: "", updated_at: "", ...x,
} as MeetingPlan);

test("nowVN gives Vietnam local time whatever the browser zone", () => {
  expect(nowVN(new Date("2026-12-17T20:30:00Z"))).toBe("2026-12-18T03:30"); // UTC+7
});

test("planPhase: upcoming, live, ended, cancelled", () => {
  const p = plan({});
  expect(planPhase(p, "2026-12-18T09:59")).toBe("upcoming");
  expect(planPhase(p, "2026-12-18T10:00")).toBe("live");
  expect(planPhase(p, "2026-12-18T11:00")).toBe("ended");
  expect(planPhase(plan({ status: "cancelled" }), "2026-12-18T09:00")).toBe("cancelled");
});

test("only the organizer edits, and only before the start", () => {
  expect(canEditPlan(plan({}), "2026-12-18T09:00")).toBe(true);
  expect(canEditPlan(plan({ my_role: "attendee" }), "2026-12-18T09:00")).toBe(false);
  expect(canEditPlan(plan({}), "2026-12-18T10:30")).toBe(false);
});

test("minutesBetween crosses days", () => {
  expect(minutesBetween("2026-12-31T23:30", "2027-01-01T00:15")).toBe(45);
});

test("countdowns never round up: 90 min is 1 h 30, not 2 h", () => {
  expect(splitMinutes(90)).toEqual({ d: 0, h: 1, m: 30 });
  expect(splitMinutes(59.9)).toEqual({ d: 0, h: 0, m: 59 });
});
