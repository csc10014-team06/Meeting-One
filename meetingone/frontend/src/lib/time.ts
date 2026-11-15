import { lang, locale, t } from "@/i18n";

// All times are milliseconds in state and props (team rule 3). The ONLY place that divides by 1000 is msToSeconds.

export function msToSeconds(ms: number): number {
  return Math.max(0, ms) / 1000;
}

export function secondsToMs(s: number): number {
  return Math.round(s * 1000);
}

/** 83_400 -> "01:23"; over an hour -> "1:02:03". */
export function fmtClock(ms: number): string {
  const total = Math.floor(Math.max(0, ms) / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

const WD = { vi: ["CN", "T2", "T3", "T4", "T5", "T6", "T7"], en: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] };
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "T7, 24/10" (vi) or "Sat, Oct 24" (en). */
function shortDay(date: Date, d: string, mo: string): string {
  return lang === "en" ? `${WD.en[date.getDay()]}, ${MON[Number(mo) - 1]} ${Number(d)}` : `${WD.vi[date.getDay()]}, ${d}/${mo}`;
}

/** Deadline "YYYY-MM-DDTHH:MM" (local, D10). 23:59 means only the day was said -> date only. */
export function fmtDeadline(deadline: string | null | undefined): string {
  if (!deadline) return t.myTasks.noDate;
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(deadline);
  if (!m) return deadline;
  const [, y, mo, d, hh, mi] = m;
  const date = new Date(Number(y), Number(mo) - 1, Number(d));
  const day = shortDay(date, d, mo);
  return hh === "23" && mi === "59" ? day : `${hh}:${mi} ${day}`;
}

/** Whole days from today (local) to the deadline's day; negative = overdue. */
export function daysUntil(deadline: string, now: Date = new Date()): number {
  const [y, mo, d] = deadline.slice(0, 10).split("-").map(Number);
  const a = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const b = new Date(y, mo - 1, d).getTime();
  return Math.round((b - a) / 86_400_000);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return lang === "en" ? `${MON[Number(m) - 1]} ${Number(d)}, ${y}` : `${d}/${m}/${y}`;
}

/** "Thứ Bảy, 14/11/2026" / "Saturday, Nov 14, 2026": the date line under a page title. */
export function fmtLongDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const date = new Date(y, m - 1, d);
  const wd = date.toLocaleDateString(locale, { weekday: "long" });
  return `${wd.charAt(0).toUpperCase()}${wd.slice(1)}, ${fmtDate(iso)}`;
}

/** Today's local date as YYYY-MM-DD. */
export function todayIso(now: Date = new Date()): string {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

/** 2_880_000 -> "48 phút" / "48 min" (whole minutes, at least 1). */
export function fmtMinutes(ms: number | null | undefined): string {
  const n = Math.max(1, Math.round((ms ?? 0) / 60_000));
  return lang === "en" ? `${n} min` : `${n} phút`;
}
