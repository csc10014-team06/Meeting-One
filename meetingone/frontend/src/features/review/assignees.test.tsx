// D17: several assignees per task - picker logic, the picker itself, and the per-person flag pill.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import type { Flag, MyTask, TaskAssignee } from "@/api/types";
import { t } from "@/i18n";
import { AssigneeList, personFlagged } from "@/features/tasks/AssigneeStatus";
import { hasAssignee, tasksFor } from "@/features/projects/ProjectPage";
import { reassignOptions } from "@/features/tasks/FlagsPage";
import {
  AssigneePicker, MAX_ASSIGNEES, type Picked, addEveryone, addPicked, assigneesPayload, availableOptions, needsPerson,
  personOptions, pickedFromRows, removePicked,
} from "./TaskDialogs";

const m = {
  participants: [
    { user_id: 3, display_name: "N.Nhật", full_name: "Nguyễn Phạm Minh Nhật", has_voice_sample: false, role: "member" as const },
    { user_id: 4, display_name: "M.Nhật", full_name: "Đỗ Minh Nhật", has_voice_sample: false, role: "host" as const },
  ],
  guests: [{ guest_id: 7, display_name: "Chị Lan" }],
};
const opts = personOptions(m);
const row = (x: Partial<TaskAssignee>): TaskAssignee =>
  ({ speaker_id: null, display_name: null, user_id: null, guest_id: null, ...x });

describe("assignee picker logic", () => {
  it("adds a person once, with the plain name (no Guest tag) on the chip", () => {
    const a = addPicked([], "g:7", opts);
    expect(a).toEqual([{ value: "g:7", name: "Chị Lan" }]);
    expect(addPicked(a, "g:7", opts)).toBe(a); // duplicate
    expect(addPicked(a, "u:99", opts)).toBe(a); // not in the meeting
    expect(addPicked(a, "", opts)).toBe(a);
  });

  it("'Mọi người' adds every participant and guest not picked yet, keeping the existing order", () => {
    const start: Picked[] = [{ value: "", name: "Lan" }, { value: "u:4", name: "M.Nhật" }];
    const all = addEveryone(start, opts);
    expect(all.map((p) => p.value)).toEqual(["", "u:4", "u:3", "g:7"]);
    expect(addEveryone(all, opts)).toEqual(all);
    expect(availableOptions(opts, all)).toEqual([]);
    expect(availableOptions(opts, start).map((o) => o.value)).toEqual(["u:3", "g:7"]);
  });

  it("removes by position and builds the payload from resolved people only, without duplicates", () => {
    const list: Picked[] = [{ value: "u:3", name: "N.Nhật" }, { value: "", name: "Lan" }, { value: "g:7", name: "Chị Lan" }, { value: "u:3", name: "N.Nhật" }];
    expect(assigneesPayload(list)).toEqual([{ user_id: 3 }, { guest_id: 7 }]);
    expect(removePicked(list, 1).map((p) => p.value)).toEqual(["u:3", "g:7", "u:3"]);
    expect(assigneesPayload([])).toEqual([]);
  });

  it("stops at the backend's cap", () => {
    const many = Array.from({ length: MAX_ASSIGNEES + 2 }, (_, i) => ({ value: `u:${i + 1}`, label: `P${i + 1}`, text: `P${i + 1}` }));
    expect(addEveryone([], many)).toHaveLength(MAX_ASSIGNEES);
  });

  it("reads the server rows (unresolved AI names keep value '') and knows when confirm is blocked", () => {
    const p = pickedFromRows([row({ user_id: 3, display_name: "N.Nhật" }), row({ display_name: "Lan", speaker_id: "spk_02" })]);
    expect(p).toEqual([{ value: "u:3", name: "N.Nhật" }, { value: "", name: "Lan" }]);
    expect(needsPerson(p)).toBe(true);
    expect(needsPerson([])).toBe(true);
    expect(needsPerson([p[0]])).toBe(false);
  });
});

function Harness({ initial, onChange }: { initial: Picked[]; onChange: (v: Picked[]) => void }) {
  const [v, setV] = useState(initial);
  return <AssigneePicker value={v} options={opts} onChange={(x) => { setV(x); onChange(x); }} />;
}

describe("AssigneePicker", () => {
  it("shows chips (the unresolved one as a warning), removes with × and adds everyone with the button", () => {
    const seen: Picked[][] = [];
    render(<Harness initial={[{ value: "u:3", name: "N.Nhật" }, { value: "", name: "Lan" }]} onChange={(x) => seen.push(x)} />);
    const chips = screen.getByRole("list", { name: t.review.assignee });
    expect(within(chips).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["N.Nhật", "Lan (?)"]);
    expect(within(chips).getByText("Lan (?)")).toHaveClass("warn");
    // adding is locked until the unknown name is removed (it would be dropped silently otherwise)
    expect(screen.getByRole("button", { name: new RegExp(t.review.everyone) })).toBeDisabled();
    expect(screen.getByText(t.review.removeUnresolvedFirst)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: t.review.removePerson("Lan (?)") }));
    expect(seen.at(-1)!.map((p) => p.value)).toEqual(["u:3"]);

    fireEvent.click(screen.getByRole("button", { name: new RegExp(t.review.everyone) }));
    expect(seen.at(-1)!.map((p) => p.value)).toEqual(["u:3", "u:4", "g:7"]);
    expect(screen.getByRole("button", { name: new RegExp(t.review.everyone) })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: t.review.addPerson })).toHaveTextContent(t.review.noOneLeft);
  });

  it("adds one person from the add-select (only people not picked yet are offered)", async () => {
    const seen: Picked[][] = [];
    render(<Harness initial={[{ value: "u:3", name: "N.Nhật" }]} onChange={(x) => seen.push(x)} />);
    const sel = screen.getByRole("combobox", { name: t.review.addPerson });
    sel.focus();
    fireEvent.keyDown(sel, { key: "Enter" });
    expect(await screen.findByRole("option", { name: `Chị Lan · ${t.guests.tag}` })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "N.Nhật" })).toBeNull();
    fireEvent.click(screen.getByRole("option", { name: "M.Nhật" }));
    expect(seen.at(-1)).toEqual([{ value: "u:3", name: "N.Nhật" }, { value: "u:4", name: "M.Nhật" }]);
  });
});

const flag = (uid: number, resolved = false): Flag => ({
  flag_id: uid, reason: "blocked", note: null, by: { user_id: uid, display_name: `u${uid}` }, suggested: null,
  created_at: "", resolved_at: resolved ? "2026-12-01T00:00:00Z" : null, resolution: null, reply: null,
});

describe("per-person flag (D17, no work status since D20)", () => {
  it("each assignee is listed; only a person with an open flag shows Flagged", () => {
    const rows = [
      row({ user_id: 3, display_name: "N.Nhật" }),
      row({ user_id: 4, display_name: "M.Nhật" }),
      row({ guest_id: 7, display_name: "Chị Lan" }),
    ];
    render(<AssigneeList rows={rows} flags={[flag(4), flag(3, true)]} />);
    const items = screen.getAllByTestId("assignee");
    expect(items).toHaveLength(3);
    expect(within(items[0]).queryByText(t.tm.flagged)).toBeNull(); // 3's flag is resolved
    expect(within(items[1]).getByText(t.tm.flagged)).toBeInTheDocument();
    expect(within(items[2]).queryByText(t.tm.flagged)).toBeNull();
    expect(items[2]).toHaveTextContent(t.guests.tag);
  });

  it("an unresolved name is marked (?)", () => {
    render(<AssigneeList rows={[row({ display_name: "Lan" })]} />);
    expect(screen.getByTestId("assignee")).toHaveTextContent("Lan (?)");
  });

  it("personFlagged ignores resolved flags, other people's flags and guests", () => {
    expect(personFlagged({ user_id: 3 }, [flag(3, true), flag(4)])).toBe(false);
    expect(personFlagged({ user_id: 3 }, [flag(3)])).toBe(true);
    expect(personFlagged({ user_id: null }, [flag(3)])).toBe(false);
  });

  it("project filter and member task counts match any assignee", () => {
    const mk = (rows: TaskAssignee[], flags: Flag[] = []) => ({ assignees: rows, flags }) as unknown as MyTask;
    const tasks = [
      mk([row({ user_id: 3 }), row({ user_id: 4 })]),
      mk([row({ user_id: 4 }), row({ user_id: 3 })], [flag(3)]),
      mk([row({ guest_id: 7 })]),
    ];
    expect(tasks.filter((x) => hasAssignee(x, 4))).toHaveLength(2);
    expect(tasksFor(tasks, 3)).toBe(2);
    expect(tasksFor(tasks, 5)).toBe(0);
  });

  it("the flags reassign picker leaves out the flagger, not the other assignees", () => {
    expect(reassignOptions(m.participants, { by: { user_id: 3, display_name: "N.Nhật" } }).map((p) => p.user_id)).toEqual([4]);
  });
});
