// Planned meetings (D20/D21: /meeting-plans). Times are local "YYYY-MM-DDTHH:MM" in Asia/Ho_Chi_Minh, as the server
// stores and checks them; the helpers below compare them with "now" in that zone, whatever the browser's zone is.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { wk } from "./work";
import type { MeetingPlan, MeetingPlanCreate, MeetingPlanUpdate } from "./types";

export const pk = {
  plans: ["meeting-plans"] as const,
  plan: (id: number) => ["meeting-plans", "one", id] as const,
};

export type PlansQuery = { from?: string; to?: string; project_id?: number; include_cancelled?: boolean };

/** Plans I organise, attend, or that belong to one of my projects. Without `from` the server lists from now on. */
export function usePlans(q: PlansQuery = {}, enabled = true) {
  return useQuery({
    queryKey: [...pk.plans, q],
    queryFn: () => api<{ items: MeetingPlan[] }>("/meeting-plans", { query: q }),
    enabled,
  });
}

export function usePlan(id: number) {
  return useQuery({ queryKey: pk.plan(id), queryFn: () => api<MeetingPlan>(`/meeting-plans/${id}`), enabled: id > 0 });
}

function useRefreshPlans() {
  const qc = useQueryClient();
  return (p?: MeetingPlan) => {
    qc.invalidateQueries({ queryKey: pk.plans });
    qc.invalidateQueries({ queryKey: wk.notes });
    if (p) qc.setQueryData(pk.plan(p.plan_id), p);
  };
}

export function useCreatePlan() {
  const refresh = useRefreshPlans();
  return useMutation({
    mutationFn: (b: MeetingPlanCreate) => api<MeetingPlan>("/meeting-plans", { json: b }),
    onSuccess: refresh,
  });
}

export function useUpdatePlan(id: number) {
  const refresh = useRefreshPlans();
  return useMutation({
    mutationFn: (b: MeetingPlanUpdate) => api<MeetingPlan>(`/meeting-plans/${id}`, { method: "PATCH", json: b }),
    onSuccess: refresh,
  });
}

export function useCancelPlan(id: number) {
  const refresh = useRefreshPlans();
  return useMutation({
    mutationFn: () => api<MeetingPlan>(`/meeting-plans/${id}/cancel`, { method: "POST" }),
    onSuccess: refresh,
  });
}

/** Organizer only, before the start, when the plan has no link (the server answers 503 meet_failed when Google
 *  Meet is not configured or refuses). */
export function useCreateMeetLink(id: number) {
  const refresh = useRefreshPlans();
  return useMutation({
    mutationFn: () => api<MeetingPlan>(`/meeting-plans/${id}/meet-link`, { method: "POST" }),
    onSuccess: refresh,
  });
}

// ---- time helpers -------------------------------------------------------------------------------------------------

const VN = "Asia/Ho_Chi_Minh";

/** Now as local "YYYY-MM-DDTHH:MM" in Vietnam time (the plans' clock). */
export function nowVN(now: Date = new Date()): string {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: VN, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(now).map((x) => [x.type, x.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

/** nowVN() that moves on every 30 s, so countdowns, "live" and "ended" change without a reload. */
export function useNowVN(everyMs = 30_000): string {
  const [now, setNow] = useState(() => nowVN());
  useEffect(() => {
    const id = setInterval(() => setNow(nowVN()), everyMs);
    return () => clearInterval(id);
  }, [everyMs]);
  return now;
}

/** "25 phút", "1 giờ 30 phút", "3 ngày": whole units, never rounded up. */
export function splitMinutes(mins: number): { d: number; h: number; m: number } {
  const m = Math.max(0, Math.floor(mins));
  return { d: Math.floor(m / 1440), h: Math.floor((m % 1440) / 60), m: m % 60 };
}

export type PlanPhase = "upcoming" | "live" | "ended" | "cancelled";

/** Where a plan is in its life: cancelled, before the start, between start and end, or after the end. */
export function planPhase(p: Pick<MeetingPlan, "status" | "starts_at" | "ends_at">, now = nowVN()): PlanPhase {
  if (p.status === "cancelled") return "cancelled";
  if (now < p.starts_at) return "upcoming";
  if (now < p.ends_at) return "live";
  return "ended";
}

/** Minutes between two local "YYYY-MM-DDTHH:MM" values (b − a). */
export function minutesBetween(a: string, b: string): number {
  const t = (x: string) => Date.UTC(+x.slice(0, 4), +x.slice(5, 7) - 1, +x.slice(8, 10), +x.slice(11, 13), +x.slice(14, 16));
  return Math.round((t(b) - t(a)) / 60000);
}

/** The organizer can still edit or cancel: planned, and not started yet (the server answers 409 otherwise). */
export const canEditPlan = (p: MeetingPlan, now = nowVN()) => p.my_role === "organizer" && planPhase(p, now) === "upcoming";
