import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { keys } from "./meetings";
import type { Meeting, Task, TasksDocument, WorkStatus } from "./types";

/** A participant (account) or a guest of the meeting (D16); one entry of a task's assignee list (D17). */
export type Person = { user_id: number } | { guest_id: number };

export function useTasks(id: string, enabled = true) {
  return useQuery({ queryKey: keys.tasks(id), queryFn: () => api<TasksDocument>(`/meetings/${id}/tasks`), enabled });
}

export function useSummary(id: string, enabled = true) {
  return useQuery({
    queryKey: keys.summary(id),
    queryFn: () => api<{ meeting_id: string; summary: string | null }>(`/meetings/${id}/summary`).then((r) => r.summary),
    enabled,
  });
}

export type TaskPatch = Partial<{
  title: string;
  /** Old single-assignee form; prefer `assignees`. Never send both. */
  assignee: Person | null;
  /** D17: replaces the whole list in this order; [] = nobody. */
  assignees: Person[];
  deadline: string | null;
  deadline_text: string | null;
  status: "draft" | "approved" | "rejected";
}>;

function useTaskCacheUpdate(id: string) {
  const qc = useQueryClient();
  return (t: Task) => {
    qc.setQueryData<TasksDocument>(keys.tasks(id), (doc) =>
      doc ? { ...doc, tasks: doc.tasks.some((x) => x.task_id === t.task_id) ? doc.tasks.map((x) => (x.task_id === t.task_id ? t : x)) : [...doc.tasks, t] } : doc);
    qc.invalidateQueries({ queryKey: keys.meeting(id), exact: true });
  };
}

export function useUpdateTask(id: string) {
  const update = useTaskCacheUpdate(id);
  return useMutation({
    mutationFn: ({ taskId, patch }: { taskId: string; patch: TaskPatch }) =>
      api<Task>(`/meetings/${id}/tasks/${taskId}`, { method: "PATCH", json: patch }),
    onSuccess: update,
  });
}

export type TaskCreate = {
  title: string;
  /** D17: several people, no duplicates ([] = nobody). Not together with assignee_user_id / assignee_guest_id. */
  assignees?: Person[];
  assignee_user_id?: number | null;
  assignee_guest_id?: number | null;
  deadline: string | null;
  deadline_text: string | null;
  evidence: { segment_id: string; quote?: string }[];
};

export function useCreateTask(id: string) {
  const update = useTaskCacheUpdate(id);
  return useMutation({ mutationFn: (b: TaskCreate) => api<Task>(`/meetings/${id}/tasks`, { json: b }), onSuccess: update });
}

/** Host sets the work status / note of a guest's part of a task (D17: guests cannot sign in). After confirm only. */
export function useUpdateGuestWork(id: string) {
  const update = useTaskCacheUpdate(id);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ taskId, guestId, patch }: { taskId: string; guestId: number; patch: { work_status?: WorkStatus; progress_note?: string | null } }) =>
      api<Task>(`/meetings/${id}/tasks/${taskId}/assignees/guest/${guestId}`, { method: "PATCH", json: patch }),
    onSuccess: (t) => {
      update(t);
      for (const k of [["projects"], ["project"], ["my-tasks"]]) qc.invalidateQueries({ queryKey: k });
    },
  });
}

export function useConfirmMeeting(id: string) {
  const qc = useQueryClient();
  return useMutation({
    // v2 review (D13): confirming approves every kept draft; only kept tasks without an assignee block it
    mutationFn: () => api<Meeting>(`/meetings/${id}/confirm`, { method: "POST", json: { approve_drafts: true } }),
    onSuccess: (m) => {
      qc.setQueryData(keys.meeting(id), m);
      qc.invalidateQueries({ queryKey: keys.tasks(id) });
      qc.invalidateQueries({ queryKey: keys.meetings });
      qc.invalidateQueries({ queryKey: ["my-tasks"] });
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["project"] });
    },
  });
}

/** Why confirm is refused, from the 409 body (draft tasks, kept tasks without an assignee). */
export function confirmBlockers(details: Record<string, unknown> | undefined): { drafts: string[]; unassigned: string[] } {
  const arr = (v: unknown) => (Array.isArray(v) ? v.map(String) : []);
  return { drafts: arr(details?.draft_task_ids), unassigned: arr(details?.unassigned_task_ids) };
}

/** An assignee row that is neither an account nor a guest: a name the AI heard that nobody resolved yet (D17). */
export const isUnresolved = (a: { user_id?: number | null; guest_id?: number | null }) => !a.user_id && !a.guest_id;

/** Client-side mirror of the confirm rule (with approve_drafts), to explain before the user presses the button:
 *  a kept task needs at least one assignee and no unresolved AI name (D17). */
export function localBlockers(tasks: Task[]) {
  return {
    drafts: [] as string[],
    unassigned: tasks
      .filter((t) => t.status !== "rejected" && (!t.assignees.length || t.assignees.some(isUnresolved)))
      .map((t) => t.task_id),
  };
}
