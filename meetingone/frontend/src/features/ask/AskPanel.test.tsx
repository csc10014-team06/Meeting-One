import { act, fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import type { AskAnswer, Transcript } from "@/api/types";
import { AskPanel } from "./AskPanel";

const { mutate, openSegment } = vi.hoisted(() => ({ mutate: vi.fn(), openSegment: vi.fn() }));
vi.mock("@/api/ask", () => ({ useAsk: () => ({ mutate, isPending: false, isError: false }) }));
vi.mock("@/features/meetings/segmentLink", () => ({ useOpenSegment: () => openSegment }));

const transcript: Transcript = {
  format_version: "1.0.0", meeting_id: "m1", meeting_date: "2026-11-16", timezone: "Asia/Ho_Chi_Minh",
  audio: { file_name: "a.wav", duration_ms: 20_000, language: "vi-VN" },
  speakers: [{ speaker_id: "spk_01", display_name: "Vy" }],
  segments: [{ segment_id: "seg_0001", speaker_id: "spk_01", start_ms: 12_000, end_ms: 15_000, text: "Vy gửi báo cáo." }],
};

beforeEach(() => { mutate.mockReset(); openSegment.mockReset(); });

test("shows an answer and clickable transcript citation", () => {
  render(<AskPanel meetingId="m1" transcript={transcript} />);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Ai gửi báo cáo?" } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
  const answer: AskAnswer = { found: true, answer: "Vy gửi báo cáo.", citations: [{ segment_id: "seg_0001", quote: "Vy gửi báo cáo.", speaker_id: "spk_01", speaker_name: "Vy", start_ms: 12_000, end_ms: 15_000 }] };
  act(() => mutate.mock.calls[0][1].onSuccess(answer));
  expect(document.querySelector(".ask-answer")).toHaveTextContent("Vy gửi báo cáo.");
  fireEvent.click(screen.getByRole("button", { name: /Vy · 00:12/ }));
  expect(openSegment).toHaveBeenCalledWith({ meetingId: "m1", segmentId: "seg_0001", startMs: 12_000,
    endMs: 15_000, speaker: "Vy", quote: "Vy gửi báo cáo." });
});

test("shows the no-answer message when the transcript has no evidence", () => {
  render(<AskPanel meetingId="m1" transcript={transcript} />);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Câu hỏi" } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
  act(() => mutate.mock.calls[0][1].onSuccess({ found: false, answer: null, citations: [] }));
  expect(screen.getByText("Không tìm thấy trong cuộc họp")).toBeInTheDocument();
  expect(screen.getByText(/Thử hỏi theo cách khác/)).toBeInTheDocument();
});
