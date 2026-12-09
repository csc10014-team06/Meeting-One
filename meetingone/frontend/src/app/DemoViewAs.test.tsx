import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { t } from "@/i18n";
import { ViewAsCard } from "./DemoViewAs";
import { setViewAs } from "./viewAs";

afterEach(() => setViewAs("host"));

describe("role preview card (Profile)", () => {
  it("switches between Participant and Host", () => {
    render(<ViewAsCard />);
    fireEvent.click(screen.getByRole("button", { name: t.demo.participant }));
    expect(screen.getByRole("button", { name: t.demo.participant })).toHaveAttribute("aria-pressed", "true");
    expect(localStorage.getItem("mo_view_as")).toBe("participant");
    fireEvent.click(screen.getByRole("button", { name: t.demo.host }));
    expect(screen.getByRole("button", { name: t.demo.host })).toHaveAttribute("aria-pressed", "true");
  });
});
