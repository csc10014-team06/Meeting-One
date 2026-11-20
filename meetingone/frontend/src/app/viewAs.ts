// v2 "Demo · View as": preview the app as a participant of the meetings you host. It only changes what the screen
// shows (my_role is treated as "member"); the server still checks the real role on every request.
import { useSyncExternalStore } from "react";

export type ViewAs = "host" | "participant";
const KEY = "mo_view_as";
const subs = new Set<() => void>();

function read(): ViewAs {
  try {
    return localStorage.getItem(KEY) === "participant" ? "participant" : "host";
  } catch {
    return "host";
  }
}

let current: ViewAs = read();

export function setViewAs(v: ViewAs): void {
  current = v;
  try {
    localStorage.setItem(KEY, v);
  } catch {
    /* private mode: kept until reload */
  }
  subs.forEach((f) => f());
}

export function useViewAs(): ViewAs {
  return useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => current, () => "host");
}

/** The meeting as seen in the chosen view: a host previewing as participant gets my_role "member". */
export function asViewed<T extends { my_role?: string }>(m: T, view: ViewAs): T {
  return view === "participant" && m.my_role === "host" ? { ...m, my_role: "member" } : m;
}
