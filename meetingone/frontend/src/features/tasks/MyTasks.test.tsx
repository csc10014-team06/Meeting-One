import { fireEvent, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { Flag, MyTask, User } from "@/api/types";
import { type MyTasksResponse, wk } from "@/api/work";
import { UserProvider } from "@/app/AuthProvider";
import { PlayerProvider } from "@/player/PlayerProvider";
import { ToastProvider } from "@/ui";
import { t } from "@/i18n";
import { MyTasksPage, othersFlagged } from "./MyTasksPage";

const me: User = { user_id: 2, email: "vy@x.vn", full_name: "Thái Hà Vy", display_name: "Vy", nicknames: [], has_voice_sample: true, created_at: "" };

const flagBy = (id: number, uid: number, name: string): Flag => ({
  flag_id: id, reason: "not_my_task", note: null, by: { user_id: uid, display_name: name }, suggested: { user_id: 3, display_name: "An" },
  created_at: new Date().toISOString(), resolved_at: null, resolution: null, reply: null,
});

function task(id: string, extra: Partial<MyTask> = {}): MyTask {
  return {
    task_id: id, title: `Việc ${id}`, assignee: { speaker_id: null, display_name: "Vy", user_id: 2 }, deadline: null, deadline_text: null,
    assignees: [{ speaker_id: null, display_name: "Vy", user_id: 2, guest_id: null }],
    evidence: [{ segment_id: "seg_0001", quote: "gửi bảng", start_ms: 0, end_ms: 4000, speaker_id: "spk_01", text: "Mình gửi bảng" }],
    confidence: null, status: "approved", source: "ai", updated_at: "",
    trello_url: null, exported_at: "2026-11-16T10:00:00.000Z", export_error: null,
    meeting: { meeting_id: "m1", title: "Sprint 3", meeting_date: "2026-11-16", host: { user_id: 1, display_name: "Long" } },
    project: { project_id: 7, name: "Library app", archived: false }, flag: null, flags: extra.flag ? [extra.flag] : [], ...extra,
  };
}

function setup(items: MyTask[], path = "/tasks") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const data: MyTasksResponse = {
    items,
    flagged: items.filter((x) => x.flag).length,
    projects: [{ project_id: 7, name: "Library app", archived: false }],
  };
  qc.setQueryData(wk.myTasks, data);
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <UserProvider value={me}>
          <ToastProvider><PlayerProvider><MyTasksPage /></PlayerProvider></ToastProvider>
        </UserProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("D20: My tasks is a read-only list: no board, no status select, no progress note", () => {
  setup([task("a", { deadline: "2026-12-20T23:59" }), task("b")]);
  expect(screen.getByRole("heading", { name: t.tm.title })).toBeInTheDocument();
  const group = screen.getByRole("heading", { name: "Library app" }).closest("section")!;
  expect(within(group).getByText("Việc a")).toBeInTheDocument();
  expect(within(group).getByText("Việc b")).toBeInTheDocument();
  expect(screen.queryByRole("region")).toBeNull(); // no board columns
  expect(screen.queryByRole("combobox")).toBeNull(); // no status select
  fireEvent.click(within(group).getByRole("button", { name: `${t.v3.more}: Việc a` }));
  expect(screen.getAllByRole("menuitem").map((x) => x.textContent)).toEqual([t.tm.flag, t.tm.openMeeting]);
});

test("flagging needs a reason", () => {
  setup([task("a")]);
  fireEvent.click(screen.getByRole("button", { name: `${t.v3.more}: Việc a` }));
  fireEvent.click(screen.getByRole("menuitem", { name: t.tm.flag }));
  fireEvent.click(screen.getByRole("button", { name: t.tm.send }));
  expect(screen.getByRole("alert")).toHaveTextContent(t.tm.errReason);
  fireEvent.click(screen.getByRole("radio", { name: t.tm.reasons.wrong_deadline }));
  expect(screen.queryByText(t.tm.errReason)).toBeNull();
});

test("my own flag shows its reason and a Withdraw button instead of the menu", () => {
  setup([task("c", { flag: flagBy(1, 2, "Vy") })]);
  const row = screen.getByText("Việc c").closest("article")!;
  expect(within(row).getByText(t.tm.flagged)).toBeInTheDocument();
  expect(within(row).getByText(new RegExp(t.tm.reasons.not_my_task))).toBeInTheDocument();
  expect(within(row).getByRole("button", { name: t.tm.withdraw })).toBeInTheDocument();
  expect(within(row).queryByRole("button", { name: `${t.v3.more}: Việc c` })).toBeNull();
});

test("project chips filter the list", () => {
  setup([task("a"), task("z", { project: null })]);
  fireEvent.click(screen.getByRole("button", { name: "Library app" }));
  expect(screen.queryByText("Việc z")).toBeNull();
  expect(screen.getByText("Việc a")).toBeInTheDocument();
});

test("D17: another assignee's flag shows on my row, and I can still flag it myself", () => {
  const other = flagBy(9, 5, "An");
  setup([task("a", { flags: [other] })]);
  const row = screen.getByText("Việc a").closest("article")!;
  expect(within(row).getByText(t.tm.otherFlagged("An"))).toBeInTheDocument();
  expect(within(row).queryByRole("button", { name: t.tm.withdraw })).toBeNull();
  fireEvent.click(within(row).getByRole("button", { name: `${t.v3.more}: Việc a` }));
  expect(screen.getByRole("menuitem", { name: t.tm.flag })).toBeInTheDocument();
  expect(othersFlagged({ flag: other, flags: [other] })).toBeNull(); // my own flag is not "someone else"
});
