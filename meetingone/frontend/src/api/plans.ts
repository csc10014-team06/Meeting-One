import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { MeetingPlan, MeetingPlanCreate } from "./types";

export const planKeys = { all: ["meeting-plans"] as const };

/** Upcoming planned meetings the user organises, attends, or sees through a project (GET /meeting-plans). */
export function usePlans() {
  return useQuery({ queryKey: planKeys.all, queryFn: () => api<{ items: MeetingPlan[] }>("/meeting-plans").then((r) => r.items) });
}

/** POST /meeting-plans: the server queues the invitation e-mails and the 1-hour reminder. */
export function useCreatePlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: MeetingPlanCreate) => api<MeetingPlan>("/meeting-plans", { method: "POST", json: body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: planKeys.all }),
  });
}

/** POST /meeting-plans/{id}/cancel: organiser only; attendees get a cancellation e-mail. */
export function useCancelPlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api<MeetingPlan>(`/meeting-plans/${id}/cancel`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: planKeys.all }),
  });
}
