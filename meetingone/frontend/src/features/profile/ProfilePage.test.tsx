import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import type { User } from "@/api/types";
import { ApiError } from "@/api/client";
import { UserProvider } from "@/app/AuthProvider";
import { ToastProvider } from "@/ui";
import { t } from "@/i18n";
import { ProfilePage, TRELLO_NAME, trelloErr } from "./ProfilePage";

const me: User = { user_id: 2, email: "vy@x.vn", full_name: "Thái Hà Vy", display_name: "Vy", nicknames: [], has_voice_sample: false, created_at: "" };

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function setup(user: User) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <UserProvider value={user}>
          <ToastProvider><ProfilePage /></ToastProvider>
        </UserProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

test("Trello: linking sends the typed username to PATCH /me", async () => {
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ ...me, trello_username: "vy_t" }));
  setup(me);
  const link = screen.getByRole("button", { name: t.profile.trelloLink });
  expect(link).toBeDisabled(); // nothing typed yet
  fireEvent.change(screen.getByLabelText(t.profile.trelloLabel), { target: { value: "@vy_t" } });
  fireEvent.click(link);
  await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
  const [url, init] = fetchSpy.mock.calls[0];
  expect(String(url)).toContain("/me");
  expect(init?.method).toBe("PATCH");
  expect(JSON.parse(String(init?.body))).toEqual({ trello_username: "@vy_t" });
});

test("Trello: a name in the wrong format is refused before calling the server", () => {
  const fetchSpy = vi.spyOn(globalThis, "fetch");
  setup(me);
  fireEvent.change(screen.getByLabelText(t.profile.trelloLabel), { target: { value: "vy t" } });
  expect(screen.getByText(t.profile.trelloBadFormat)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: t.profile.trelloLink })).toBeDisabled();
  expect(fetchSpy).not.toHaveBeenCalled();
});

test("Trello: the server's answer is shown in plain words", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    json({ error: { code: "conflict", message: "this Trello account is already linked to another MeetingOne account", details: { field: "trello_username" } } }, 409),
  );
  setup(me);
  fireEvent.change(screen.getByLabelText(t.profile.trelloLabel), { target: { value: "long_h" } });
  fireEvent.click(screen.getByRole("button", { name: t.profile.trelloLink }));
  expect(await screen.findByRole("alert")).toHaveTextContent(t.profile.trelloTaken);
});

test("Trello: a linked account shows its name and can be unlinked", async () => {
  const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ ...me, trello_username: null }));
  setup({ ...me, trello_username: "vy_t" });
  expect(screen.getByText(t.profile.trelloLinked("vy_t"))).toBeInTheDocument();
  expect(screen.queryByLabelText(t.profile.trelloLabel)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: t.profile.trelloUnlink }));
  await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
  expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ trello_username: null });
});

test("trelloErr maps every server answer", () => {
  expect(trelloErr(null)).toBeNull();
  expect(trelloErr(new ApiError(409, "conflict", "x", { field: "trello_username" }))).toBe(t.profile.trelloTaken);
  expect(trelloErr(new ApiError(409, "conflict", "the Trello export is off on this server"))).toBe(t.profile.trelloOff);
  expect(trelloErr(new ApiError(422, "invalid_request", "no Trello account has this username"))).toBe(t.profile.trelloNotFound);
  expect(trelloErr(new ApiError(422, "invalid_request", "a Trello username has at least 3 …"))).toBe(t.profile.trelloBadFormat);
  expect(trelloErr(new ApiError(502, "trello_unavailable", "x"))).toBe(t.profile.trelloUnavailable);
  expect(TRELLO_NAME.test("@Long_H")).toBe(true);
  expect(TRELLO_NAME.test("ab")).toBe(false);
});
