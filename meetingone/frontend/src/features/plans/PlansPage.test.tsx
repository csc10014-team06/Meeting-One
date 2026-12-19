import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { nowVN, pk } from "@/api/plans";
import type { MeetingPlan } from "@/api/types";
import { wk } from "@/api/work";
import { t } from "@/i18n";
import { PlansPage } from "./PlansPage";

const org = { user_id: 1, display_name: "Long" };
const plan = (id: number, title: string, starts: string, ends: string, x: Partial<MeetingPlan> = {}): MeetingPlan => ({
  plan_id: id, title, agenda: null, project: null, organizer: org, starts_at: starts, ends_at: ends, status: "planned",
  meet_url: "https://meet.google.com/aaa-bbbb-ccc", meet_state: "manual", meet_error: null, meeting_id: null,
  attendees: [org, { user_id: 7, display_name: "Vy" }], my_role: "organizer", created_at: "", updated_at: "", ...x,
} as MeetingPlan);

test("upcoming plans are grouped by day, the live one first with its Join button, no link -> a quiet pill", () => {
  const now = nowVN();
  const day = now.slice(0, 10);
  const later = new Date(Date.UTC(+day.slice(0, 4), +day.slice(5, 7) - 1, +day.slice(8, 10) + 2)).toISOString().slice(0, 10);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData([...pk.plans, { from: day, project_id: undefined, include_cancelled: true }], { items: [
    plan(1, "Đang họp", `${day}T00:00`, `${day}T23:59`),
    plan(2, "Họp sau", `${later}T10:00`, `${later}T11:00`, { meet_url: null, meet_state: "none" }),
    plan(3, "Họp đã huỷ", `${later}T14:00`, `${later}T15:00`, { status: "cancelled" }),
  ] });
  qc.setQueryData([...wk.projects, false], { items: [], active: 0, archived: 0 });
  render(<QueryClientProvider client={qc}><MemoryRouter><PlansPage /></MemoryRouter></QueryClientProvider>);
  const days = screen.getAllByRole("region");
  expect(days).toHaveLength(2);
  expect(within(days[0]).getByText("Đang họp")).toBeInTheDocument();
  expect(within(days[0]).getByText(t.plans.live)).toBeInTheDocument();
  expect(within(days[0]).getByRole("link", { name: new RegExp(t.plans.joinMeet) })).toHaveAttribute("href", "https://meet.google.com/aaa-bbbb-ccc");
  expect(within(days[1]).getByText(t.plans.meetLater)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Họp sau/ })).toHaveAttribute("href", "/plans/2");
  // a cancelled plan that was still ahead stays in Upcoming, marked, without a Join button
  const cancelled = screen.getByText("Họp đã huỷ").closest(".plan-row")!;
  expect(within(cancelled as HTMLElement).getByText(t.plans.cancelled)).toBeInTheDocument();
  expect(within(cancelled as HTMLElement).queryByRole("link", { name: new RegExp(t.plans.joinMeet) })).toBeNull();
});
