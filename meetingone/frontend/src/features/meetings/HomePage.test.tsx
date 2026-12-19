import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { Meeting, Project, User } from "@/api/types";
import { keys } from "@/api/meetings";
import { wk } from "@/api/work";
import { UserProvider } from "@/app/AuthProvider";
import { t } from "@/i18n";
import { fmtLongDate, todayIso } from "@/lib/time";
import { setViewAs } from "@/app/viewAs";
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

function setup(review = false) {
  const today = todayIso();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData([...keys.meetings, 100], {
    items: [meeting("m1", "Sprint 1", "2026-10-01", 7), meeting("m2", "Sprint 2", "2026-11-01", 7), meeting("m3", "Kickoff", "2026-11-20", 8),
      meeting("m4", "Một mình", "2026-09-01", null), { ...meeting("m5", "Họp tới", today, 8), ...(review ? { review_state: "in_review" } : {}) }],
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

test("D20 home: featured meeting + waiting card, no task cards; projects newest first, the arrow opens meetings", () => {
  setup();
  const top = screen.getByRole("region", { name: t.home.myMeetings });
  // nothing needs me (all confirmed): the newest meeting is featured, the waiting count is 0
  expect(within(top).getByRole("heading", { name: "Họp tới" })).toBeInTheDocument();
  expect(within(top).getByText(t.fig.waiting)).toBeInTheDocument();
  expect(within(top).getByText("0")).toBeInTheDocument();
  const box = screen.getByRole("region", { name: t.fig.projectsSec });
  const names = within(box).getAllByRole("link").filter((a) => a.getAttribute("href")?.startsWith("/projects/")).map((a) => a.getAttribute("href"));
  expect(names).toEqual(["/projects/8", "/projects/7"]); // Tết had the latest meeting
  const arrow = screen.getByRole("button", { name: t.home3.showMeetings("Library app") });
  expect(arrow).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByText("Sprint 1")).toBeNull();
  fireEvent.click(arrow);
  expect(screen.getByRole("button", { name: t.home3.hideMeetings("Library app") })).toHaveAttribute("aria-expanded", "true");
  const list = document.getElementById("hp-p-7")!;
  expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([expect.stringContaining("Sprint 2"), expect.stringContaining("Sprint 1")]);
  expect(within(list).getByText(t.home3.seeAll(3))).toBeInTheDocument(); // project has 3 meetings, I see 2
  fireEvent.click(screen.getByRole("button", { name: t.home3.showMeetings(t.home3.noProject) }));
  expect(screen.getByText("Một mình")).toBeInTheDocument();
});

test("the calendar lists upcoming meetings and the meetings of a picked day", () => {
  const today = setup();
  const upcoming = screen.getByRole("region", { name: t.home3.upcoming });
  expect(within(upcoming).getByText("Họp tới")).toBeInTheDocument();
  expect(within(upcoming).queryByText("Kickoff")).toBeNull(); // in the past
  fireEvent.click(screen.getByRole("button", { name: `${fmtLongDate(today)} · ${t.home3.count(1)}` }));
  expect(within(screen.getByRole("region", { name: fmtLongDate(today) })).getByText("Họp tới")).toBeInTheDocument();
});

test("view as member: no host action on the featured card and no 'needs your review' chip", () => {
  setup(true);
  expect(screen.getByRole("link", { name: t.fig.reviewTasks })).toBeInTheDocument(); // as host
  cleanup();
  setViewAs("participant");
  try {
    setup(true);
    expect(screen.queryByRole("link", { name: t.fig.reviewTasks })).toBeNull();
    expect(screen.queryByText(t.fig.needReview)).toBeNull();
  } finally {
    setViewAs("host");
  }
});
