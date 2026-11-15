import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { keys } from "./meetings";
import type { Meeting, MyTask, Task, TasksDocument, WorkStatus } from "./types";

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
  assignee: { user_id: number | null } | null;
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
  assignee_user_id: number | null;
  deadline: string | null;
  deadline_text: string | null;
  evidence: { segment_id: string; quote?: string }[];
};

export function useCreateTask(id: string) {
  const update = useTaskCacheUpdate(id);
  return useMutation({ mutationFn: (b: TaskCreate) => api<Task>(`/meetings/${id}/tasks`, { json: b }), onSuccess: update });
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
    },
  });
}

export function useMyTasks(status?: WorkStatus | "") {
  return useQuery({
    queryKey: ["my-tasks", status ?? ""],
    queryFn: () => api<{ items: MyTask[] }>("/me/tasks", { query: { status } }).then((r) => r.items),
  });
}

export function useUpdateMyTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ meetingId, taskId, work_status }: { meetingId: string; taskId: string; work_status: WorkStatus }) =>
      api<MyTask>(`/me/tasks/${meetingId}/${taskId}`, { method: "PATCH", json: { work_status } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["my-tasks"] }),
  });
}

/** Why confirm is refused, from the 409 body (draft tasks, kept tasks without an assignee). */
export function confirmBlockers(details: Record<string, unknown> | undefined): { drafts: string[]; unassigned: string[] } {
  const arr = (v: unknown) => (Array.isArray(v) ? v.map(String) : []);
  return { drafts: arr(details?.draft_task_ids), unassigned: arr(details?.unassigned_task_ids) };
}

/** Client-side mirror of the confirm rule (with approve_drafts), to explain before the user presses the button. */
export function localBlockers(tasks: Task[]) {
  return {
    drafts: [] as string[],
    unassigned: tasks.filter((t) => t.status !== "rejected" && !t.assignee.user_id).map((t) => t.task_id),
  };
}
