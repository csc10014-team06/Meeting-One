import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { User } from "@/api/types";
import { t } from "@/i18n";
import { ToastProvider } from "@/ui";
import { AppShell } from "./AppShell";
import { UserProvider } from "./AuthProvider";

const me: User = { user_id: 1, email: "long@x.vn", full_name: "Trần Hoàng Long", display_name: "Long", nicknames: [], has_voice_sample: true, created_at: "" };

function phone(matches: boolean) {
  window.matchMedia = ((q: string) => ({ matches, media: q, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;
}

function shell() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><UserProvider value={me}><ToastProvider><AppShell><p>page</p></AppShell></ToastProvider></UserProvider></MemoryRouter>
    </QueryClientProvider>,
  );
  return document.getElementById("app-sidebar")!;
}

test("on a phone the closed drawer is inert; opening focuses inside, closing gives focus back to the menu button", () => {
  phone(true);
  const aside = shell();
  expect(aside).toHaveAttribute("inert");
  const toggle = screen.getByRole("button", { name: t.fig.openMenu });
  fireEvent.click(toggle);
  expect(aside).not.toHaveAttribute("inert");
  expect(aside.contains(document.activeElement)).toBe(true);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(aside).toHaveAttribute("inert");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: t.fig.openMenu }));
});

test("on a desktop the sidebar is never inert", () => {
  phone(false);
  expect(shell()).not.toHaveAttribute("inert");
});
