import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Transcript } from "@/api/types";
import { PlayerProvider } from "@/player/PlayerProvider";
import { evidenceHighlight, TranscriptView } from "./TranscriptView";

const tr: Transcript = {
  format_version: "1.0.0", meeting_id: "m1", meeting_date: "2026-11-16", timezone: "Asia/Ho_Chi_Minh",
  audio: { file_name: "a.wav", duration_ms: 20000, language: "vi-VN" },
  speakers: [{ speaker_id: "spk_01", display_name: "Vy" }, { speaker_id: "spk_02", display_name: null }],
  segments: [
    { segment_id: "seg_0001", speaker_id: "spk_01", start_ms: 0, end_ms: 4000, text: "Mình sẽ gửi bảng đối chiếu trước 10 giờ tối." },
    { segment_id: "seg_0002", speaker_id: "spk_02", start_ms: 4200, end_ms: 9000, text: "Ok, cảm ơn Vy." },
  ],
};

function wrap(ui: React.ReactNode) {
  return render(<QueryClientProvider client={new QueryClient()}><PlayerProvider>{ui}</PlayerProvider></QueryClientProvider>);
}

test("evidence quote is highlighted only when it is a strict part of its own segment", () => {
  expect(evidenceHighlight({ meetingId: "m1", segmentId: "seg_0001", quote: "gửi bảng đối chiếu" }, "m1", tr.segments))
    .toEqual({ segmentId: "seg_0001", quote: "gửi bảng đối chiếu" });
  expect(evidenceHighlight({ meetingId: "m1", segmentId: "seg_0002", quote: "Ok, cảm ơn Vy." }, "m1", tr.segments)).toBeNull(); // whole line
  expect(evidenceHighlight({ meetingId: "other", segmentId: "seg_0001", quote: "gửi" }, "m1", tr.segments)).toBeNull();
});

test("renders the marked quote, speaker names and unnamed speakers", () => {
  wrap(<TranscriptView meetingId="m1" transcript={tr} highlight={{ segmentId: "seg_0001", quote: "trước 10 giờ tối" }} />);
  expect(screen.getByText("trước 10 giờ tối").tagName).toBe("MARK");
  expect(screen.getByText("Vy")).toBeInTheDocument();
  expect(screen.getByText("Người nói 2")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Sửa câu/ })).toBeNull(); // read-only by default
});

test("the host gets an inline editor; search filters lines", () => {
  wrap(<TranscriptView meetingId="m1" transcript={tr} editable />);
  fireEvent.click(screen.getByRole("button", { name: "Sửa câu 00:04" }));
  expect(screen.getByRole("textbox", { name: "Sửa câu" })).toHaveValue("Ok, cảm ơn Vy.");
  fireEvent.change(screen.getByRole("textbox", { name: "Tìm trong bản ghi…" }), { target: { value: "bảng" } });
  expect(screen.queryByText("Ok, cảm ơn Vy.")).toBeNull();
});

test("?seg= focus (Search hit, Ask citation) marks that line", () => {
  wrap(<TranscriptView meetingId="m1" transcript={tr} focusSegmentId="seg_0002" />);
  const line = screen.getByText("Ok, cảm ơn Vy.").closest("button")!;
  expect(line.className).toContain("hl");
  expect(screen.getByText("Mình sẽ gửi bảng đối chiếu trước 10 giờ tối.").closest("button")!.className).not.toContain("hl");
});
