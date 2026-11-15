import { confirmBlockers, localBlockers } from "./tasks";
import type { Task } from "./types";

const task = (id: string, status: Task["status"], user_id: number | null): Task => ({
  task_id: id, title: id, status, confidence: null, deadline: null, evidence: [{ segment_id: "seg_0001", quote: "x" }],
  assignee: { speaker_id: null, display_name: null, user_id },
});

test("confirm is blocked by drafts and by kept tasks without an assignee; rejected tasks do not count", () => {
  const b = localBlockers([task("a", "draft", 1), task("b", "approved", null), task("c", "rejected", null), task("d", "approved", 2)]);
  expect(b).toEqual({ drafts: ["a"], unassigned: ["b"] });
});

test("409 details are read safely", () => {
  expect(confirmBlockers({ draft_task_ids: ["task_0001"], unassigned_task_ids: [] })).toEqual({ drafts: ["task_0001"], unassigned: [] });
  expect(confirmBlockers(undefined)).toEqual({ drafts: [], unassigned: [] });
});
