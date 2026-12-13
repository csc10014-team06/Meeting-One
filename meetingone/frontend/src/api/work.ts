// Projects, My tasks, flags and notifications (D15). Query keys are shared so one mutation refreshes every
// screen that shows the same task (My tasks, project page, home, flags page, sidebar badges). No work status (D20).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { keys as meetingKeys } from "./meetings";
import type {
  FlagItem, FlagReason, Meeting, MyTask, NotificationList, Page, Project, ProjectBrief, ProjectOverview,
} from "./types";

export const wk = {
  myTasks: ["my-tasks"] as const,
  projects: ["projects"] as const,
  project: (id: number) => ["project", id] as const,
  overview: (id: number) => ["project", id, "overview"] as const,
  flags: ["flags"] as const,
  notes: ["notifications"] as const,
};

/** Everything that shows my tasks, flags or project counts. */
function useRefreshWork() {
  const qc = useQueryClient();
  return () => {
    for (const k of [wk.myTasks, wk.projects, ["project"], wk.flags, wk.notes]) qc.invalidateQueries({ queryKey: k });
  };
}

// ---- my tasks (read-only, D20) -----------------------------------------------------------------------------------

/** `flagged` = how many of my tasks carry my own open flag. */
export type MyTasksResponse = { items: MyTask[]; flagged: number; projects: ProjectBrief[] };

export function useMyTasks() {
  return useQuery({ queryKey: wk.myTasks, queryFn: () => api<MyTasksResponse>("/me/tasks") });
}

export function useFlagTask() {
  const refresh = useRefreshWork();
  return useMutation({
    mutationFn: ({ task, reason, note, suggested_user_id }: { task: MyTask; reason: FlagReason; note: string | null; suggested_user_id: number | null }) =>
      api<MyTask>(`/me/tasks/${task.meeting.meeting_id}/${task.task_id}/flag`, { json: { reason, note, suggested_user_id } }),
    onSuccess: refresh,
  });
}

export function useWithdrawFlag() {
  const refresh = useRefreshWork();
  return useMutation({
    mutationFn: (task: MyTask) => api<MyTask>(`/me/tasks/${task.meeting.meeting_id}/${task.task_id}/flag`, { method: "DELETE" }),
    onSuccess: refresh,
  });
}

// ---- flags (host) -----------------------------------------------------------------------------------------------

export type FlagsResponse = { items: FlagItem[]; resolved: FlagItem[]; projects: ProjectBrief[] };

export function useFlags() {
  return useQuery({ queryKey: wk.flags, queryFn: () => api<FlagsResponse>("/flags") });
}

export type Resolve =
  | { action: "keep"; reply?: string | null }
  | { action: "edit"; title?: string; deadline?: string | null; reply?: string | null }
  | { action: "reassign"; user_id: number; reply?: string | null }
  | { action: "remove"; reply?: string | null };

export function useResolveFlag() {
  const refresh = useRefreshWork();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ flagId, body }: { flagId: number; body: Resolve }) => api<FlagItem>(`/flags/${flagId}/resolve`, { json: body }),
    onSuccess: (f) => {
      refresh();
      qc.invalidateQueries({ queryKey: meetingKeys.tasks(f.task.meeting.meeting_id) });
    },
  });
}

// ---- projects ---------------------------------------------------------------------------------------------------

export type ProjectsResponse = { items: Project[]; active: number; archived: number };

export function useProjects(archived = false) {
  return useQuery({ queryKey: [...wk.projects, archived], queryFn: () => api<ProjectsResponse>("/projects", { query: { archived } }) });
}

export function useProject(id: number) {
  return useQuery({ queryKey: wk.project(id), queryFn: () => api<Project>(`/projects/${id}`), enabled: id > 0 });
}

export function useProjectOverview(id: number) {
  return useQuery({ queryKey: wk.overview(id), queryFn: () => api<ProjectOverview>(`/projects/${id}/overview`), enabled: id > 0 });
}

export function useProjectMeetings(id: number) {
  return useQuery({
    queryKey: [...meetingKeys.meetings, "project", id],
    queryFn: () => api<Page<Meeting>>("/meetings", { query: { project_id: id, limit: 100 } }),
    enabled: id > 0,
  });
}

export type ProjectBody = { name: string; description: string | null; start_date: string | null; end_date: string | null };

export function useCreateProject() {
  const refresh = useRefreshWork();
  return useMutation({
    mutationFn: (b: ProjectBody & { member_ids: number[] }) => api<Project>("/projects", { json: b }),
    onSuccess: refresh,
  });
}

export function useUpdateProject(id: number) {
  const refresh = useRefreshWork();
  return useMutation({
    mutationFn: (b: Partial<ProjectBody> & { archived?: boolean }) => api<Project>(`/projects/${id}`, { method: "PATCH", json: b }),
    onSuccess: refresh,
  });
}

export function useProjectMember(id: number) {
  const refresh = useRefreshWork();
  return useMutation({
    mutationFn: ({ userId, add }: { userId: number; add: boolean }) => add
      ? api<Project>(`/projects/${id}/members`, { json: { user_id: userId } })
      : api<Project>(`/projects/${id}/members/${userId}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
}

// ---- notifications ----------------------------------------------------------------------------------------------

export function useNotifications() {
  return useQuery({
    queryKey: wk.notes,
    queryFn: () => api<NotificationList>("/me/notifications"),
    refetchInterval: 30_000, // no push in the MVP: poll
  });
}

export function useMarkRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids?: number[]) => api<NotificationList>("/me/notifications/read", { json: ids ? { ids } : {} }),
    onSuccess: (d) => qc.setQueryData(wk.notes, d),
  });
}
