import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { Meeting, Task } from "@/api/types";
import { printPath } from "@/api/export";
import { ExportDialog } from "./ExportDialog";
import { PrintPage } from "./PrintPage";
import { dueDate, summaryPoints, tasksByPerson } from "./exportDoc";

const { mutate, data } = vi.hoisted(() => ({ mutate: vi.fn(), data: {} as Record<string, unknown> }));
vi.mock("@/api/export", async (orig) => ({
  ...(await orig<typeof import("@/api/export")>()),
  useDownloadMarkdown: () => ({ mutate, isPending: false, error: null }),
}));
vi.mock("@/api/meetings", () => ({
  useMeeting: () => ({ data: data.meeting, isLoading: false, error: null }),
}));
vi.mock("@/api/tasks", () => ({
  useSummary: () => ({ data: data.summary, isLoading: false, error: null }),
  useTasks: () => ({ data: { tasks: data.tasks }, isLoading: false, error: null }),
}));

const meeting = (over: Partial<Meeting> = {}) => ({
  meeting_id: "m1", title: "Họp tuần 3", meeting_date: "2026-11-16", status: "done", review_state: "in_review",
  host: { user_id: 1, display_name: "Long" }, participants: [{ user_id: 1, display_name: "Long" }, { user_id: 2, display_name: "Vy" }],
  my_role: "member", audio: { file_name: "a.wav", duration_ms: 65_000, language: "vi-VN" }, is_demo: false, simulated: false,
  guests: [], created_at: "", ...over,
}) as unknown as Meeting;

// like the API: `assignees` is the full list (D17) and `assignee` its first entry
const vy = { speaker_id: "spk_01", display_name: "Vy", user_id: 2, guest_id: null };
const task = (id: string, over: Partial<Task> = {}): Task => ({
  task_id: id, title: `Việc ${id}`, assignee: vy, assignees: [vy],
  deadline: "2026-11-20T23:59", deadline_text: "thứ sáu", confidence: 0.42, status: "draft",
  evidence: [{ segment_id: "seg_0001", quote: "Vy gửi <b>báo cáo</b>.", start_ms: 12_000, end_ms: 15_000, speaker_id: "spk_01" }],
  ...over,
} as Task);

function renderPrint() {
  return render(
    <MemoryRouter initialEntries={["/meetings/m1/print?auto=0"]}>
      <Routes><Route path="/meetings/:id/print" element={<PrintPage />} /></Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  mutate.mockReset();
  Object.assign(data, { meeting: meeting(), summary: "Câu một. Câu hai.\n\n- Ý ba", tasks: [] });
});

const hoa = { speaker_id: null, display_name: "Cô Hoa", user_id: null, guest_id: 7 };
const nobody = { speaker_id: "spk_02", display_name: null, user_id: null, guest_id: null };

test("summary points: one per sentence or line, names with a dot and abbreviations kept whole", () => {
  expect(summaryPoints("Nhóm họp ngày 19/12. M.Nhật demo ở TP. Hồ Chí Minh. Xong API? Hết")).toEqual(
    ["Nhóm họp ngày 19/12.", "M.Nhật demo ở TP. Hồ Chí Minh.", "Xong API?", "Hết"]);
  expect(summaryPoints("- Một\n• Hai\n\n2) Ba")).toEqual(["Một", "Hai", "Ba"]);
  expect(summaryPoints(null)).toEqual([]);
});

test("tasks by person: every assignee, by name, unidentified last, by deadline, rejected left out", () => {
  const groups = tasksByPerson([
    task("a", { assignees: [vy, hoa] } as Partial<Task>),
    task("b", { deadline: null }),
    task("c", { deadline: "2026-11-18T09:00" }),
    task("d", { assignee: nobody, assignees: [nobody] } as Partial<Task>),
    task("e", { status: "rejected", assignees: [hoa] } as Partial<Task>),
  ]);
  expect(groups.map((g) => g.name)).toEqual(["Cô Hoa", "Vy", null]);
  expect(groups.map((g) => g.tasks.map((x) => x.task_id))).toEqual([["a"], ["c", "a", "b"], ["d"]]);
});

test("deadlines never guess; 23:59 (only the day was said, D10) shows the date only", () => {
  expect(dueDate("2026-11-20T23:59")).toBe("20/11/2026");
  expect(dueDate("2026-11-20T17:00")).toBe("20/11/2026 17:00");
  expect(dueDate(null)).toBeNull();
  expect(printPath("a/b")).toBe("/meetings/a%2Fb/print");
});

test("export dialog has no options: PDF or Markdown of the same document", () => {
  render(<ExportDialog m={meeting()} open onOpenChange={() => {}} />);
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.getByText(/Bản nháp AI/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Tải Markdown (.md)" }));
  expect(mutate).toHaveBeenCalledTimes(1);
  expect(mutate.mock.calls[0][0]).toBeUndefined();
});

test("print page: summary bullets, tasks by person with deadlines, nothing else", () => {
  data.tasks = [task("t1", { title: "Gửi báo cáo" }),
                task("t2", { status: "rejected", title: "Bị loại" }),
                task("t3", { title: "Việc chưa rõ", assignee: { speaker_id: null, display_name: null, user_id: null }, assignees: [],
                             deadline: null, deadline_text: "tuần sau" } as Partial<Task>)];
  const { container } = renderPrint();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Biên bản họp: Họp tuần 3");
  expect(screen.getByText("Ngày họp: 16/11/2026")).toBeInTheDocument();
  expect(screen.getByText(/BẢN NHÁP AI/)).toBeInTheDocument();
  const points = within(container.querySelector(".print-points") as HTMLElement).getAllByRole("listitem");
  expect(points.map((p) => p.textContent)).toEqual(["Câu một.", "Câu hai.", "Ý ba"]);
  const people = [...container.querySelectorAll(".print-person")];
  expect(people.map((p) => p.querySelector("h3")!.textContent)).toEqual(["Vy (1)", "Chưa xác định người phụ trách (1)"]);
  expect(people[0]).toHaveTextContent("Gửi báo cáoHạn: 20/11/2026");
  expect(people[1]).toHaveTextContent("Chưa có hạn (đã nói “tuần sau”)");
  expect(screen.queryByText("Bị loại")).toBeNull();
  // no evidence, segment ids, status, confidence or transcript
  expect(container.textContent).not.toMatch(/seg_|Bằng chứng|Bản nháp\b(?! AI)|42|tự tin|Bản ghi/);
});

test("print page: a confirmed meeting has no draft banner", () => {
  data.meeting = meeting({ review_state: "confirmed", confirmed_at: "2026-11-21T02:12:00Z" } as Partial<Meeting>);
  renderPrint();
  expect(screen.queryByText(/BẢN NHÁP AI/)).toBeNull();
});

test("print page: before the meeting is done there is nothing to export", () => {
  data.meeting = meeting({ status: "awaiting_speakers" });
  renderPrint();
  expect(screen.getByText(/chưa xử lý xong/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Tóm tắt" })).toBeNull();
});
