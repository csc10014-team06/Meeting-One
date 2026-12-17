import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Meeting } from "@/api/types";
import { t } from "@/i18n";
import { ToastProvider } from "@/ui";
import { statusInfo } from "./common";
import { ExportBanner, TrelloLink } from "./TrelloExport";

const meeting = (x: Partial<Meeting>): Meeting => ({
  meeting_id: "m1", status: "done", review_state: "confirmed", my_role: "host", export_state: null, export_error: null, ...x,
} as Meeting);

function show(m: Meeting) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><ToastProvider><ExportBanner m={m} /></ToastProvider></QueryClientProvider>);
}

test("nothing before the meeting is confirmed, or when the server's export is off", () => {
  show(meeting({ review_state: "in_review", export_state: "pending" }));
  expect(document.querySelector(".trello-bar")).toBeNull();
  show(meeting({ export_state: null }));
  expect(document.querySelector(".trello-bar")).toBeNull();
});

test("done: the green bar, no Retry", () => {
  show(meeting({ export_state: "done" }));
  expect(screen.getByRole("status")).toHaveTextContent(t.trello.state.done);
  expect(screen.queryByRole("button", { name: new RegExp(t.trello.retry) })).toBeNull();
});

test("failed: the host sees the reason and Retry; a member sees neither", () => {
  show(meeting({ export_state: "failed", export_error: "Trello unreachable" }));
  expect(screen.getByText("Trello unreachable")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: new RegExp(t.trello.retry) })).toBeInTheDocument();
});

test("a member sees the state only", () => {
  show(meeting({ my_role: "member", export_state: "partial", export_error: "secret" }));
  expect(screen.getByRole("status")).toHaveTextContent(t.trello.state.partial);
  expect(screen.queryByText("secret")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

test("a confirmed meeting whose tasks are all in Trello says so in its status pill", () => {
  expect(statusInfo(meeting({ export_state: "done" }))[0]).toBe(t.trello.exported);
  expect(statusInfo(meeting({ export_state: "fake" }))[0]).toBe(t.status.confirmed);
});

test("the card link opens Trello in a new tab, and is absent without a real card", () => {
  const { rerender } = render(<TrelloLink url="https://trello.com/c/abc" title="Việc a" />);
  const a = screen.getByRole("link", { name: `${t.trello.open}: Việc a` });
  expect(a).toHaveAttribute("href", "https://trello.com/c/abc");
  expect(a).toHaveAttribute("target", "_blank");
  rerender(<TrelloLink url={null} />);
  expect(screen.queryByRole("link")).toBeNull();
});
