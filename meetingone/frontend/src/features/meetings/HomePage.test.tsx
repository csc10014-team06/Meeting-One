import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { Meeting, Project, User } from "@/api/types";
import { keys } from "@/api/meetings";
import { wk } from "@/api/work";
import { UserProvider } from "@/app/AuthProvider";
import { t } from "@/i18n";
import { todayIso } from "@/lib/time";
import { HomePage } from "./HomePage";

const me: User = { user_id: 1, email: "long@x.vn", full_name: "Trần Hoàng Long", display_name: "Long", nicknames: [], has_voice_sample: true, created_at: "" };
const host = { user_id: 1, display_name: "Long", full_name: "Trần Hoàng Long", email: "long@x.vn", has_voice_sample: true };

function project(id: number, name: string, last: string | null, meetings: number): Project {
  return {
    project_id: id, name, description: null, start_date: null, end_date: null, archived: false, owner: host, my_role: "owner",
    members: [{ ...host, role: "owner" }], stats: { meetings, tasks: 0, flagged: 0, last_meeting_date: last }, created_at: "",
  } as Project;
}
function meeting(id: string, title: string, date: string, pid: number | null): Meeting {
  return {
    meeting_id: id, title, meeting_date: date, status: "done", review_state: "confirmed", host, participants: [], guests: [],
    my_role: "host", project: pid ? { project_id: pid, name: `P${pid}`, archived: false } : null, created_at: `${date}T09:00:00`,
  } as unknown as Meeting;
}

function setup(extraMeetings: Meeting[] = []) {
  const today = todayIso();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData([...keys.meetings, 100], {
    items: [meeting("m1", "Sprint 1", "2026-10-01", 7), meeting("m2", "Sprint 2", "2026-11-01", 7), meeting("m3", "Kickoff", "2026-11-20", 8),
      meeting("m4", "Một mình", "2026-09-01", null), meeting("m5", "Next up", today, 8), ...extraMeetings],
    total: 5, limit: 100, offset: 0,
  });
  qc.setQueryData([...wk.projects, false], { items: [project(7, "Library app", "2026-11-01", 3), project(8, "Tết", today, 2)], active: 2, archived: 0 });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><UserProvider value={me}><HomePage /></UserProvider></MemoryRouter>
    </QueryClientProvider>,
  );
  return today;
}

test("home shows the most recent meeting and opens selected project details", () => {
  setup();
  const recent = screen.getByRole("region", { name: t.redesign.recentMeeting });
  expect(within(recent).getByRole("heading", { name: "Next up" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: t.redesign.openMeeting })).toHaveAttribute("href", "/meetings/m5");
  expect(screen.getByText(t.redesign.noInboxItems)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: new RegExp(t.redesign.openTasks) })).toHaveAttribute("href", "/tasks");
  fireEvent.click(screen.getByRole("button", { name: /Library app/ }));
  expect(screen.getByRole("heading", { name: "Library app" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: new RegExp(t.redesign.openProject) })).toHaveAttribute("href", "/projects/7");
});

test("the home page picks the most recent completed meeting", () => {
  setup();
  const recent = screen.getByRole("region", { name: t.redesign.recentMeeting });
  expect(within(recent).getByRole("heading", { name: "Next up" })).toBeInTheDocument();
  expect(within(recent).queryByRole("heading", { name: "Kickoff" })).toBeNull();
});

test("host mode only shows speaker assignment and review for meetings I host", () => {
  const anotherMeeting = (id: string, title: string, status: string, reviewState: string) => ({
    ...meeting(id, title, "2026-11-20", 7), my_role: "member", status, review_state: reviewState,
  } as unknown as Meeting);
  setup([
    anotherMeeting("other-speakers", "Other host speakers", "awaiting_speakers", "confirmed"),
    anotherMeeting("other-review", "Other host review", "done", "in_review"),
  ]);
  expect(screen.queryByText(t.redesign.assignSpeakers)).toBeNull();
  expect(screen.queryByText(t.redesign.reviewMeeting)).toBeNull();
});
