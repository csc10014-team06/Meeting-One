import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { SearchPage as SearchPageData } from "@/api/types";
import { t } from "@/i18n";
import { SearchBox } from "./SearchBox";
import { SearchPage } from "./SearchPage";

const playSegment = vi.fn();

vi.mock("@/player/PlayerProvider", () => ({
  usePlayer: () => ({
    playSegment,
    toggle: vi.fn(),
    seekMs: vi.fn(),
    state: { meetingId: null, clip: null, currentMs: 0, durationMs: 0, playing: false },
  }),
}));

function LocationProbe() {
  const loc = useLocation();
  return <div data-testid="loc">{loc.pathname + loc.search}</div>;
}

function renderSearch(initialEntry = "/search?q=ngan") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <SearchBox />
        <Routes>
          <Route path="/search" element={<SearchPage />} />
          <Route path="/meetings/:id" element={<LocationProbe />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function jsonResponse(body: SearchPageData) {
  return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.restoreAllMocks();
  playSegment.mockReset();
});

describe("SearchPage and SearchBox", () => {
  test("renders grouped hits with <mark>, speaker fallback, and mm:ss; click plays and navigates", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({
        total: 2,
        limit: 20,
        offset: 0,
        items: [
          {
            meeting_id: "mtg_2",
            meeting_title: "Họp ngân sách Q4",
            meeting_date: "2026-11-18",
            segment_id: "seg_0005",
            speaker_id: "spk_01",
            speaker_name: "N.Nhật",
            start_ms: 83000,
            end_ms: 88000,
            snippet: [{ text: "Chốt ", hit: false }, { text: "ngân", hit: true }, { text: " sách tuần này.", hit: false }],
          },
          {
            meeting_id: "mtg_1",
            meeting_title: null,
            meeting_date: "2026-11-16",
            segment_id: "seg_0001",
            speaker_id: "spk_02",
            speaker_name: null,
            start_ms: 5000,
            end_ms: 9000,
            snippet: [{ text: "Ngân", hit: true }, { text: " sách dự phòng.", hit: false }],
          },
        ],
      }),
    );

    renderSearch("/search?q=ng%C3%A2n");

    expect(await screen.findByText("Họp ngân sách Q4")).toBeInTheDocument();
    expect(screen.getByText("18/11/2026")).toBeInTheDocument();
    expect(screen.getByText("Cuộc họp chưa đặt tên")).toBeInTheDocument();
    expect(screen.getByText("Chưa xác định người nói / người phụ trách")).toBeInTheDocument();
    expect(screen.getByText("01:23")).toBeInTheDocument();

    const marks = screen.getAllByText(/ngân/i).filter((el) => el.tagName === "MARK");
    expect(marks).toHaveLength(2);

    fireEvent.click(screen.getByText("N.Nhật").closest("button")!);
    expect(playSegment).toHaveBeenCalledWith({
      meetingId: "mtg_2",
      segmentId: "seg_0005",
      startMs: 83000,
      endMs: 88000,
      speaker: "N.Nhật",
      quote: undefined,
    });
    expect(screen.getByTestId("loc")).toHaveTextContent("/meetings/mtg_2?tab=transcript&seg=seg_0005");
  });

  test("load more fetches next offset and appends results", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          total: 2,
          limit: 20,
          offset: 0,
          items: [
            {
              meeting_id: "mtg_1",
              meeting_title: "Họp A",
              meeting_date: "2026-11-18",
              segment_id: "seg_0001",
              speaker_id: "spk_01",
              speaker_name: "Long",
              start_ms: 1000,
              end_ms: 2000,
              snippet: [{ text: "Ngân", hit: true }, { text: " sách đầu.", hit: false }],
            },
          ],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          total: 2,
          limit: 20,
          offset: 1,
          items: [
            {
              meeting_id: "mtg_1",
              meeting_title: "Họp A",
              meeting_date: "2026-11-18",
              segment_id: "seg_0002",
              speaker_id: "spk_02",
              speaker_name: "Vy",
              start_ms: 6000,
              end_ms: 8000,
              snippet: [{ text: "Ngân", hit: true }, { text: " sách sau.", hit: false }],
            },
          ],
        }),
      );

    renderSearch("/search?q=ngan");
    expect(await screen.findByText("Long")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Xem thêm kết quả" }));
    expect(await screen.findByText("Vy")).toBeInTheDocument();
    expect(screen.getByText("Long")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(String(fetchSpy.mock.calls[1][0])).toContain("offset=1");
  });

  test("SearchBox keeps URL query on /search and clears on Escape", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ total: 0, limit: 20, offset: 0, items: [] }),
    );
    renderSearch("/search?q=ng%C3%A2n");

    const input = screen.getByRole("searchbox");
    expect(input).toHaveValue("ngân");
    expect(input).toHaveAttribute("placeholder", t.redesign.searchPlaceholder);
    expect(screen.queryByRole("group")).toBeNull();
    fireEvent.keyDown(input, { key: "Escape" });
    await waitFor(() => expect(input).toHaveValue(""));
  });
});
