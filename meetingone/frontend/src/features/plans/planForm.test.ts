import type { UserBrief } from "@/api/types";
import { t } from "@/i18n";
import { draftToBody, emptyDraft, serverField, validateDraft, type PlanDraft } from "./planForm";

const vy = { user_id: 7, display_name: "Vy" } as UserBrief;
const ok: PlanDraft = { ...emptyDraft(), title: " Họp tuần 5 ", date: "2026-12-20", start: "10:00", end: "11:00", people: [vy], agenda: " a\nb ", meet: "" };
const NOW = "2026-12-17T20:00";

test("a complete draft has no errors and maps to the create body", () => {
  expect(validateDraft(ok, NOW)).toEqual({});
  expect(draftToBody(ok)).toEqual({ title: "Họp tuần 5", agenda: "a\nb", project_id: null, starts_at: "2026-12-20T10:00", ends_at: "2026-12-20T11:00", attendee_ids: [7], meet_url: null });
});

test("same rules as the server: title, time, order, length, attendees, Meet link", () => {
  expect(validateDraft(emptyDraft(), NOW)).toEqual({ title: t.plans.errTitle, when: t.plans.errWhen, people: t.plans.errPeople });
  expect(validateDraft({ ...ok, date: "2026-12-17", start: "19:00", end: "20:00" }, NOW).when).toBe(t.plans.errPast);
  expect(validateDraft({ ...ok, end: "09:00" }, NOW).when).toBe(t.plans.errOrder);
  expect(validateDraft({ ...ok, start: "08:00", end: "16:30" }, NOW).when).toBe(t.plans.errLong);
  expect(validateDraft({ ...ok, meet: "https://zoom.us/j/1" }, NOW).meet).toBe(t.plans.errMeet);
  expect(validateDraft({ ...ok, meet: "https://meet.google.com/abc-defg-hij" }, NOW)).toEqual({});
});

test("server 422 fields map to the form field that shows them", () => {
  expect(serverField("starts_at")).toBe("when");
  expect(serverField("ends_at")).toBe("when");
  expect(serverField("attendee_ids")).toBe("people");
  expect(serverField("project_id")).toBeNull();
});
