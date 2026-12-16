import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { User } from "@/api/types";
import { t } from "@/i18n";
import { AppShell } from "./AppShell";
import { UserProvider } from "./AuthProvider";

const me: User = { user_id: 1, email: "long@x.vn", full_name: "Trần Hoàng Long", display_name: "Long", nicknames: [], has_voice_sample: true, created_at: "" };

beforeEach(() => vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {}))));
afterEach(() => vi.unstubAllGlobals());

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><UserProvider value={me}><AppShell><p>page</p></AppShell></UserProvider></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("phone menu drawer (Figma S9 - Mobile Navigation)", () => {
  it("opens from the menu button, focuses Close, and closes with Escape", () => {
    setup();
    const open = screen.getByRole("button", { name: t.a11y.openMenu });
    expect(open).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(open);
    expect(open).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: t.a11y.closeMenu })).toHaveFocus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(open).toHaveAttribute("aria-expanded", "false");
    expect(open).toHaveFocus();
  });

  it("holds upload, profile and the account menu with Sign out", () => {
    setup();
    fireEvent.click(screen.getByRole("button", { name: t.a11y.openMenu }));
    const drawer = document.getElementById("app-sidebar")!;
    expect(drawer.querySelector('a[href="/meetings/new?mode=upload"]')).not.toBeNull();
    expect(drawer.querySelector('a[href="/profile"]')).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t.v3.account }));
    expect(screen.getByRole("menuitem", { name: t.common.signOut })).toBeInTheDocument();
  });

  it("closes when a link inside it is followed", () => {
    setup();
    const open = screen.getByRole("button", { name: t.a11y.openMenu });
    fireEvent.click(open);
    fireEvent.click(document.querySelector<HTMLAnchorElement>('#app-sidebar a[href="/projects"]')!);
    expect(open).toHaveAttribute("aria-expanded", "false");
  });
});
