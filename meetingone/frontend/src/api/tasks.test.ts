import { confirmBlockers, isUnresolved, localBlockers } from "./tasks";
import type { Task, TaskAssignee } from "./types";

const row = (x: Partial<TaskAssignee>): TaskAssignee =>
  ({ speaker_id: null, display_name: null, user_id: null, guest_id: null, ...x });

const task = (id: string, status: Task["status"], user_id: number | null): Task => ({
  task_id: id, title: id, status, confidence: null, deadline: null, evidence: [{ segment_id: "seg_0001", quote: "x" }],
  assignee: { speaker_id: null, display_name: null, user_id },
  assignees: user_id ? [row({ user_id, display_name: `u${user_id}` })] : [],
  trello_url: null, exported_at: null, export_error: null,
});

test("confirm (approve_drafts, D13) is blocked only by kept tasks without an assignee; removed tasks do not count", () => {
  const b = localBlockers([task("a", "draft", 1), task("b", "approved", null), task("c", "rejected", null), task("d", "approved", 2), task("e", "draft", null)]);
  expect(b).toEqual({ drafts: [], unassigned: ["b", "e"] });
});

test("a task assigned to a guest (D16) counts as assigned", () => {
  const g: Task = { ...task("g", "draft", null), assignees: [row({ display_name: "Chị Lan", guest_id: 7 })] };
  expect(localBlockers([g, task("h", "draft", null)]).unassigned).toEqual(["h"]);
});

test("D17: several people are fine, but one unresolved AI name blocks the task even next to a real person", () => {
  const many: Task = { ...task("m", "draft", 1), assignees: [row({ user_id: 1 }), row({ guest_id: 7 }), row({ user_id: 3 })] };
  const mixed: Task = { ...task("x", "approved", 1), assignees: [row({ user_id: 1 }), row({ display_name: "Lan" })] };
  const onlyAi: Task = { ...task("y", "draft", null), assignees: [row({ display_name: "Lan", speaker_id: "spk_02" })] };
  const removed: Task = { ...onlyAi, task_id: "z", status: "rejected" };
  expect(localBlockers([many, mixed, onlyAi, removed]).unassigned).toEqual(["x", "y"]);
  expect(isUnresolved(row({ display_name: "Lan" }))).toBe(true);
  expect(isUnresolved(row({ guest_id: 7 }))).toBe(false);
});

test("409 details are read safely", () => {
  expect(confirmBlockers({ draft_task_ids: ["task_0001"], unassigned_task_ids: [] })).toEqual({ drafts: ["task_0001"], unassigned: [] });
  expect(confirmBlockers(undefined)).toEqual({ drafts: [], unassigned: [] });
});
