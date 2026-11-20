import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { Select } from "./Select";

function Harness({ initial = "", onChange }: { initial?: string; onChange: (v: string) => void }) {
  const [v, setV] = useState(initial);
  return (
    <Select aria-label="Người phụ trách" value={v} emptyLabel="Chưa giao"
            onChange={(x) => { setV(x); onChange(x); }}
            options={[{ value: "3", label: "Vy" }, { value: "5", label: "Hân" }]} />
  );
}

// jsdom has no PointerEvent, so open with the keyboard (Enter, as a keyboard user would)
const open = (el: HTMLElement) => {
  el.focus();
  fireEvent.keyDown(el, { key: "Enter" });
};

describe("Select (Radix)", () => {
  it("shows the empty label when nothing is chosen and exposes the value", () => {
    render(<Harness onChange={() => {}} />);
    const trigger = screen.getByRole("combobox", { name: "Người phụ trách" });
    expect(trigger).toHaveTextContent("Chưa giao");
    expect(trigger).toHaveAttribute("data-value", "");
  });

  it("picks an option and maps the empty option back to an empty string", async () => {
    const changes: string[] = [];
    render(<Harness onChange={(v) => changes.push(v)} />);
    const trigger = screen.getByRole("combobox", { name: "Người phụ trách" });
    open(trigger);
    fireEvent.click(await screen.findByRole("option", { name: "Vy" }));
    expect(trigger).toHaveAttribute("data-value", "3");
    expect(trigger).toHaveTextContent("Vy");
    open(trigger);
    fireEvent.click(await screen.findByRole("option", { name: "Chưa giao" }));
    expect(changes).toEqual(["3", ""]);
    expect(trigger).toHaveAttribute("data-value", "");
  });
});
