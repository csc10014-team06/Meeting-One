// Pure helpers of the task manager's calendar view (no React, unit-tested in calendarGrid.test.ts).
// Dates are local "YYYY-MM-DD" strings, the same day part as a task deadline "YYYY-MM-DDTHH:MM" (D10).

export type Month = { year: number; month: number }; // month 0-11

const pad = (n: number) => String(n).padStart(2, "0");
export const isoDay = (y: number, m: number, d: number) => `${y}-${pad(m + 1)}-${pad(d)}`;

export function monthOf(iso: string): Month {
  const [y, m] = iso.split("-").map(Number);
  return { year: y, month: m - 1 };
}

export function shiftMonth({ year, month }: Month, by: number): Month {
  const n = year * 12 + month + by;
  return { year: Math.floor(n / 12), month: ((n % 12) + 12) % 12 };
}

/** The weeks of a month, Monday first: 7 cells per row, null outside the month (always 4-6 full rows). */
export function monthGrid({ year, month }: Month): (string | null)[][] {
  const first = (new Date(year, month, 1).getDay() + 6) % 7; // Monday = 0
  const days = new Date(year, month + 1, 0).getDate();
  const cells: (string | null)[] = [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => isoDay(year, month, i + 1))];
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

/** Tasks grouped by the day of their deadline; tasks without a deadline are left out (never guessed, rule 6). */
export function byDeadlineDay<T extends { deadline?: string | null }>(items: T[]): Map<string, T[]> {
  const out = new Map<string, T[]>();
  for (const x of items) {
    if (!x.deadline || !/^\d{4}-\d{2}-\d{2}/.test(x.deadline)) continue;
    const day = x.deadline.slice(0, 10);
    out.set(day, [...(out.get(day) ?? []), x]);
  }
  for (const list of out.values()) list.sort((a, b) => (a.deadline ?? "").localeCompare(b.deadline ?? ""));
  return out;
}
