// Content of the exported minutes, shared by the print page. Same rules as the Markdown export
// (backend/services/export_md.py): summary as bullet points, kept tasks grouped by person, unknowns never guessed.
import type { Task } from "@/api/types";
import { lang } from "@/i18n";

const BULLET = /^\s*(?:[-*•–]|\d+[.)])\s+/;
const SENTENCE_END = /[.!?…]+[)"”]?\s+/g;
// titles and place prefixes before a name ("TP. Hồ Chí Minh", "ThS. Lan") are not a sentence end
const ABBREV = /(?:^|\s)(?:TP|Tp|TS|ThS|PGS|GS|BS|KS|Mr|Mrs|Ms|Dr|Q|P)\.$/;
const UPPER = /^\p{Lu}/u;

/** The summary as bullet points: one per line, and a line of prose split into its sentences (a sentence ends with
 *  . ! ? or … then a space and an upper-case letter, so "M.Nhật" or "03/11/2026" are not cut). Existing markers go. */
export function summaryPoints(text: string | null | undefined): string[] {
  const points: string[] = [];
  for (const raw of (text ?? "").split("\n")) {
    const line = raw.replace(BULLET, "").trim();
    let start = 0;
    for (const mm of line.matchAll(SENTENCE_END)) {
      const end = mm.index! + mm[0].length;
      if (UPPER.test(line.slice(end, end + 1)) && !ABBREV.test(line.slice(start, end).trimEnd())) {
        points.push(line.slice(start, end).trim());
        start = end;
      }
    }
    points.push(line.slice(start).trim());
  }
  return points.filter(Boolean);
}

type Person = Task["assignees"][number];

/** Who an assignee is: an account, a guest, else a named speaker; null when nobody is identified (never guessed). */
function personKey(a: Partial<Person>): string | null {
  const name = a.display_name?.trim();
  if (!name) return null;
  if (a.user_id != null) return `u${a.user_id}`;
  if (a.guest_id != null) return `g${a.guest_id}`;
  return `n${name.toLocaleLowerCase()}`;
}

export interface PersonTasks { name: string | null; tasks: Task[] }

/** Kept tasks by person (D17: a task with several assignees is under each), people by name, the unidentified group
 *  (name null) last. Inside a group: by deadline, tasks without one last, else meeting order. */
export function tasksByPerson(tasks: Task[]): PersonTasks[] {
  const groups = new Map<string | null, PersonTasks>();
  for (const t of tasks) {
    if (t.status === "rejected") continue;
    const people: Partial<Person>[] = t.assignees?.length ? t.assignees : [t.assignee ?? {}];
    const seen = new Set<string | null>();
    for (const a of people) {
      const key = personKey(a);
      if (seen.has(key)) continue;
      seen.add(key);
      if (!groups.has(key)) groups.set(key, { name: key === null ? null : a.display_name!.trim(), tasks: [] });
      groups.get(key)!.tasks.push(t);
    }
  }
  const byDeadline = (a: Task, b: Task) =>
    a.deadline === b.deadline ? 0 : a.deadline === null ? 1 : b.deadline === null ? -1 : a.deadline < b.deadline ? -1 : 1;
  const out = [...groups.entries()].filter(([k]) => k !== null).map(([, g]) => g)
    .sort((a, b) => a.name!.localeCompare(b.name!, lang, { sensitivity: "base" }));
  if (groups.has(null)) out.push(groups.get(null)!);
  return out.map((g) => ({ ...g, tasks: [...g.tasks].sort(byDeadline) }));
}

/** "2026-11-20" -> "20/11/2026" in Vietnamese, unchanged in English; anything after the date is kept. */
export function day(value: string | null | undefined): string {
  if (!value) return "—";
  const mm = /^(\d{4})-(\d{2})-(\d{2})(.*)$/.exec(value);
  return lang === "vi" && mm ? `${mm[3]}/${mm[2]}/${mm[1]}${mm[4]}` : value;
}

/** D10 deadline as a date (and time unless it is 23:59, which means only the day was said); unknown -> null so the
 *  caller says "no deadline" plus the words that were said, never a guessed date. */
export function dueDate(deadline: string | null | undefined): string | null {
  if (!deadline) return null;
  return day(deadline.replace(/T23:59$/, "").replace("T", " "));
}
