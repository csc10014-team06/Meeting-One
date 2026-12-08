import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { Meeting, Task, Transcript } from "@/api/types";
import { includeParam, parseInclude, printPath } from "@/api/export";
import { ExportDialog } from "./ExportDialog";
import { PrintPage, clock, deadlineText } from "./PrintPage";

const { mutate, data } = vi.hoisted(() => ({ mutate: vi.fn(), data: {} as Record<string, unknown> }));
vi.mock("@/api/export", async (orig) => ({
  ...(await orig<typeof import("@/api/export")>()),
  useDownloadMarkdown: () => ({ mutate, isPending: false, error: null }),
}));
vi.mock("@/api/meetings", () => ({
  useMeeting: () => ({ data: data.meeting, isLoading: false, error: null }),
  useTranscript: () => ({ data: data.transcript, isLoading: false, error: null }),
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

const transcript: Transcript = {
  format_version: "1.0.0", meeting_id: "m1", meeting_date: "2026-11-16",
  audio: { file_name: "a.wav", duration_ms: 20_000, language: "vi-VN" },
  speakers: [{ speaker_id: "spk_01", display_name: "Vy" }, { speaker_id: "spk_02", display_name: null }],
  segments: [{ segment_id: "seg_0001", speaker_id: "spk_01", start_ms: 12_000, end_ms: 15_000, text: "Vy gửi <b>báo cáo</b>." },
             { segment_id: "seg_0002", speaker_id: "spk_02", start_ms: 3_725_000, end_ms: 3_726_000, text: "Ừ." }],
};

function renderPrint(query: string) {
  return render(
    <MemoryRouter initialEntries={[`/meetings/m1/print?auto=0&${query}`]}>
      <Routes><Route path="/meetings/:id/print" element={<PrintPage />} /></Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  mutate.mockReset();
  Object.assign(data, { meeting: meeting(), transcript, summary: "Đoạn một.\n\nĐoạn hai.", tasks: [] });
});

test("include helpers keep the fixed order and ignore unknown names", () => {
  expect(includeParam(["transcript", "summary"])).toBe("summary,transcript");
  expect(parseInclude("transcript,evil,tasks")).toEqual(["tasks", "transcript"]);
  expect(parseInclude(null)).toEqual(["summary", "tasks"]);
  expect(printPath("a/b", ["tasks"])).toBe("/meetings/a%2Fb/print?include=tasks");
});

test("deadline and clock never guess", () => {
  expect(deadlineText({ deadline: null, deadline_text: "tuần sau" })).toBe("— (“tuần sau”)");
  expect(deadlineText({ deadline: null, deadline_text: null })).toBe("—");
  expect(deadlineText({ deadline: "2026-11-20T17:00", deadline_text: null })).toBe("2026-11-20 17:00");
  expect(clock(3_725_999)).toBe("01:02:05");
});

test("export dialog downloads the chosen sections and blocks an empty choice", () => {
  render(<ExportDialog m={meeting()} open onOpenChange={() => {}} />);
  expect(screen.getByText(/Bản nháp AI/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("checkbox", { name: "Bản ghi đầy đủ" }));
  fireEvent.click(screen.getByRole("button", { name: "Tải Markdown (.md)" }));
  expect(mutate.mock.calls[0][0]).toEqual(["summary", "tasks", "transcript"]);

  for (const name of ["Biên bản", "Danh sách việc (kèm bằng chứng)", "Bản ghi đầy đủ"]) {
    fireEvent.click(screen.getByRole("checkbox", { name }));
  }
  expect(screen.getByRole("alert")).toHaveTextContent("Chọn ít nhất một phần.");
  expect(screen.getByRole("button", { name: "Tải Markdown (.md)" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "In / Lưu PDF" })).toBeDisabled();
});

test("before done only the transcript can be exported", () => {
  render(<ExportDialog m={meeting({ status: "awaiting_speakers" })} open onOpenChange={() => {}} />);
  expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Tải Markdown (.md)" }));
  expect(mutate.mock.calls[0][0]).toEqual(["transcript"]);
});

test("print page: draft banner, rejected left out, unknowns shown, no confidence, text not parsed as HTML", () => {
  data.tasks = [task("t1"), task("t2", { status: "rejected", title: "Bị loại" }),
                task("t3", { assignee: { speaker_id: null, display_name: null, user_id: null }, assignees: [], deadline: null, deadline_text: "tuần sau" })];
  const { container } = renderPrint("include=summary,tasks,transcript");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Biên bản họp: Họp tuần 3");
  expect(screen.getByText(/BẢN NHÁP AI/)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "2. Danh sách việc (2)" })).toBeInTheDocument();
  expect(screen.queryByText("Bị loại")).toBeNull();
  const rows = within(container.querySelector(".print-tasks tbody") as HTMLElement).getAllByRole("row");
  expect(rows[1]).toHaveTextContent("Chưa xác định người phụ trách");
  expect(rows[1]).toHaveTextContent("— (“tuần sau”)");
  // the "exported at" clock can contain 42 (minute 42), so leave that line out before looking for the 0.42 confidence
  expect(container.textContent!.replace(/Xuất lúc[\d\- :]+/, "")).not.toMatch(/42|tự tin/);
  expect(container.querySelector(".print-doc b")).toBeNull();  // the quote's <b> stays text
  expect(container.textContent).toContain("[00:00:12 · seg_0001 · Vy]");
  expect(container.textContent).toContain("[01:02:05] Chưa xác định người nói (spk_02):");
  expect(screen.getByText("Đoạn hai.")).toBeInTheDocument();
});

test("print page: a confirmed meeting has no draft banner and only the chosen sections", () => {
  data.meeting = meeting({ review_state: "confirmed", confirmed_at: "2026-11-21T02:12:00Z" } as Partial<Meeting>);
  renderPrint("include=summary");
  expect(screen.queryByText(/BẢN NHÁP AI/)).toBeNull();
  expect(screen.getByText(/Chủ trì Long đã xác nhận lúc 2026-11-21/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: /Danh sách việc/ })).toBeNull();
  expect(screen.queryByRole("heading", { name: /Bản ghi/ })).toBeNull();
});

test("print page: every assignee of a task and the meeting's guests (D16/D17)", () => {
  const hoa = { speaker_id: null, display_name: "Cô Hoa", user_id: null, guest_id: 7 };
  data.meeting = meeting({ guests: [{ guest_id: 7, display_name: "Cô Hoa" }] });
  data.tasks = [task("t1", { assignees: [vy, hoa] } as Partial<Task>)];
  const { container } = renderPrint("include=tasks");
  const rows = within(container.querySelector(".print-tasks tbody") as HTMLElement).getAllByRole("row");
  expect(rows[0]).toHaveTextContent("Vy, Cô Hoa");
  expect(container.textContent).toContain("Khách mời");
});
