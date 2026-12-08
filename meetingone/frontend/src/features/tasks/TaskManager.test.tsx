import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { MyTask, User } from "@/api/types";
import { type MyTasksResponse, wk } from "@/api/work";
import { UserProvider } from "@/app/AuthProvider";
import { PlayerProvider } from "@/player/PlayerProvider";
import { ToastProvider } from "@/ui";
import { t } from "@/i18n";
import { fmtLongDate, todayIso } from "@/lib/time";
import { TaskManagerPage, othersFlagged } from "./TaskManagerPage";
import { dayStatus } from "./DeadlineCalendar";

const me: User = { user_id: 2, email: "vy@x.vn", full_name: "Thái Hà Vy", display_name: "Vy", nicknames: [], has_voice_sample: true, created_at: "" };

function task(id: string, column: MyTask["column"], extra: Partial<MyTask> = {}): MyTask {
  return {
    task_id: id, title: `Việc ${id}`, assignee: { speaker_id: null, display_name: "Vy", user_id: 2 }, deadline: null, deadline_text: null,
    assignees: [{ speaker_id: null, display_name: "Vy", user_id: 2, guest_id: null, work_status: column === "flagged" ? "todo" : column, progress_note: null }],
    evidence: [{ segment_id: "seg_0001", quote: "gửi bảng", start_ms: 0, end_ms: 4000, speaker_id: "spk_01", text: "Mình gửi bảng" }],
    confidence: null, status: "approved", source: "ai", work_status: column === "flagged" ? "todo" : column, progress_note: null, updated_at: "",
    meeting: { meeting_id: "m1", title: "Sprint 3", meeting_date: "2026-11-16", host: { user_id: 1, display_name: "Long" } },
    project: { project_id: 7, name: "Library app", archived: false }, flag: null, flags: extra.flag ? [extra.flag] : [], column, ...extra,
  };
}

function setup(items: MyTask[], path = "/tasks") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const data: MyTasksResponse = {
    items,
    counts: { todo: 0, in_progress: 0, done: 0, flagged: 0 },
    projects: [{ project_id: 7, name: "Library app", archived: false }],
  };
  qc.setQueryData(wk.myTasks, data);
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <UserProvider value={me}>
          <ToastProvider><PlayerProvider><TaskManagerPage /></PlayerProvider></ToastProvider>
        </UserProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("board shows four columns and puts each task in its column", () => {
  setup([
    task("a", "todo", { progress_note: "xong giao diện" }),
    task("b", "in_progress"),
    task("c", "flagged", { flag: { flag_id: 1, reason: "not_my_task", note: null, by: { user_id: 2, display_name: "Vy" }, suggested: { user_id: 3, display_name: "An" }, created_at: new Date().toISOString(), resolved_at: null, resolution: null, reply: null } }),
  ], "/tasks?view=board");
  for (const c of ["todo", "in_progress", "done", "flagged"]) expect(screen.getByRole("region", { name: t.tm.cols[c] })).toBeInTheDocument();
  const flagged = screen.getByRole("region", { name: t.tm.cols.flagged });
  expect(within(flagged).getByText("Việc c")).toBeInTheDocument();
  expect(within(flagged).getByRole("button", { name: t.tm.withdraw })).toBeInTheDocument();
  expect(within(flagged).getByText(new RegExp(t.tm.reasons.not_my_task))).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: t.tm.cols.todo })).getByText("xong giao diện")).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: t.tm.cols.done })).getByText(t.tm.noTasks)).toBeInTheDocument();
});

test("flagging needs a reason, and the list view shows the same tasks", () => {
  setup([task("a", "todo")], "/tasks?view=board");
  fireEvent.click(screen.getByRole("button", { name: `${t.v3.more}: Việc a` }));
  fireEvent.click(screen.getByRole("menuitem", { name: t.tm.flag }));
  fireEvent.click(screen.getByRole("button", { name: t.tm.send }));
  expect(screen.getByRole("alert")).toHaveTextContent(t.tm.errReason);
  fireEvent.click(screen.getByRole("radio", { name: t.tm.reasons.wrong_deadline }));
  expect(screen.queryByText(t.tm.errReason)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: t.common.cancel }));

  fireEvent.click(screen.getByRole("button", { name: t.tm.list }));
  const table = screen.getByRole("table");
  expect(within(table).getByText("Việc a")).toBeInTheDocument();
  expect(within(table).getByText("Library app")).toBeInTheDocument();
  // v3 (Figma 14): a list row keeps its secondary actions in one ⋯ menu
  fireEvent.click(within(table).getByRole("button", { name: `${t.v3.more}: Việc a` }));
  for (const name of [t.tm.note, t.tm.flag, t.tm.openMeeting]) expect(screen.getByRole("menuitem", { name })).toBeInTheDocument();
});

test("project chips filter the board", () => {
  setup([task("a", "todo"), task("z", "todo", { project: null })], "/tasks?view=board");
  fireEvent.click(screen.getByRole("button", { name: "Library app" }));
  expect(screen.queryByText("Việc z")).toBeNull();
  expect(screen.getByText("Việc a")).toBeInTheDocument();
});

test("the task manager opens on the calendar: a day with a deadline is coloured and lists its tasks", () => {
  const today = todayIso();
  setup([task("a", "todo", { deadline: `${today}T23:59` }), task("b", "done", { deadline: `${today}T10:00` }), task("n", "todo")]);
  expect(screen.getByRole("button", { name: t.tm.calendar })).toHaveAttribute("aria-pressed", "true");
  const day = screen.getByRole("button", { name: `${fmtLongDate(today)} · ${t.cal.count(2)}` });
  expect(day).toHaveClass("has-due", "due-todo"); // To do (yellow) wins over Done (green) on the same day
  expect(screen.getByText(t.cal.noDate(1), { exact: false })).toBeInTheDocument(); // no deadline -> not on a day
  fireEvent.click(day);
  const list = screen.getByRole("region", { name: fmtLongDate(today) });
  expect(within(list).getByText("Việc a")).toBeInTheDocument();
  expect(within(list).getByText("Việc b")).toBeInTheDocument();
  expect(within(list).queryByText("Việc n")).toBeNull();
});

test("dayStatus picks the most pressing status: Flagged > To do > In progress > Done", () => {
  expect(dayStatus([task("a", "done"), task("b", "in_progress")])).toBe("in_progress");
  expect(dayStatus([task("a", "done"), task("b", "todo"), task("c", "in_progress")])).toBe("todo");
  expect(dayStatus([task("a", "todo"), task("c", "flagged")])).toBe("flagged");
  expect(dayStatus([task("a", "done")])).toBe("done");
  expect(dayStatus([])).toBeNull();
});

test("D17: another assignee's flag shows on my card, but my task stays in my own column and I can still change it", () => {
  const other = { flag_id: 9, reason: "blocked" as const, note: null, by: { user_id: 5, display_name: "An" }, suggested: null, created_at: new Date().toISOString(), resolved_at: null, resolution: null, reply: null };
  setup([task("a", "in_progress", { flags: [other] })], "/tasks?view=board");
  const col = screen.getByRole("region", { name: t.tm.cols.in_progress });
  expect(within(col).getByText("Việc a")).toBeInTheDocument();
  expect(within(col).getByText(t.tm.otherFlagged("An"))).toBeInTheDocument();
  fireEvent.click(within(col).getByRole("button", { name: `${t.v3.more}: Việc a` }));
  expect(within(col).getByRole("menuitem", { name: t.tm.flag })).toBeInTheDocument(); // I can still flag
  expect(within(col).queryByRole("button", { name: t.tm.withdraw })).toBeNull();
  expect(othersFlagged({ flag: other, flags: [other] })).toBeNull(); // my own flag is not "someone else"
});
