import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { t } from "@/i18n";
import { ViewAsCard, ViewAsPill } from "./DemoViewAs";
import { setViewAs } from "./viewAs";

afterEach(() => setViewAs("host"));

describe("role preview (Profile card + sidebar pill)", () => {
  it("shows the sidebar reminder only while previewing as a participant, and switches back in one click", () => {
    render(<><ViewAsCard /><ViewAsPill /></>);
    expect(screen.queryByRole("status")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t.demo.participant }));
    expect(screen.getByRole("status")).toHaveTextContent(t.demo.viewing);
    expect(screen.getByRole("button", { name: t.demo.participant })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: t.demo.back }));
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.getByRole("button", { name: t.demo.host })).toHaveAttribute("aria-pressed", "true");
  });
});
