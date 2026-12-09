import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { MyTask } from "@/api/types";
import { fmtLongDate, todayIso } from "@/lib/time";
import { Button, DuePill, Empty, Icon } from "@/ui";
import { t } from "@/i18n";
import { byDeadlineDay, monthGrid, monthOf, shiftMonth, type Month } from "./calendarGrid";

const key = (x: MyTask) => `${x.meeting.meeting_id}/${x.task_id}`;
// A day takes the colour of its most pressing task: Flagged red > To do yellow > In progress blue > Done green.
export const URGENCY = ["flagged", "todo", "in_progress", "done"] as const;
// status -> dot colour (v3.css .d-*)
const DOT = { flagged: "danger", todo: "warning", in_progress: "info", done: "success" } as const;
export const dayStatus = (tasks: MyTask[]) => URGENCY.find((s) => tasks.some((x) => x.column === s)) ?? null;

/** Task manager · Calendar: a month grid where every day with a deadline is coloured by its tasks' status. Clicking a day
 *  lists its tasks on the right (today at first). Tasks without a deadline are not placed on a day (rule 6); a line says how many there are. */
export function DeadlineCalendar({ items, statusPill }: { items: MyTask[]; statusPill: (x: MyTask) => React.ReactNode }) {
  const today = todayIso();
  const [month, setMonth] = useState<Month>(() => monthOf(today));
  const [picked, setPicked] = useState<string | null>(today);
  const days = useMemo(() => byDeadlineDay(items), [items]);
  const weeks = monthGrid(month);
  const noDate = items.filter((x) => !x.deadline).length;
  const label = new Date(month.year, month.month, 1).toLocaleDateString(t.cal.locale, { month: "long", year: "numeric" });
  const list = picked ? days.get(picked) ?? [] : [];

  return (
    <div className="cal-layout">
      <section className="card box cal" aria-label={t.cal.title}>
        <div className="cal-head">
          <h2 aria-live="polite">{label.charAt(0).toUpperCase() + label.slice(1)}</h2>
          <span className="cal-nav">
            <Button variant="outline" size="sm" aria-label={t.cal.prev} onClick={() => setMonth((m) => shiftMonth(m, -1))}><Icon name="chevron-left" size={14} /></Button>
            <Button variant="outline" size="sm" onClick={() => { setMonth(monthOf(today)); setPicked(today); }}>{t.cal.today}</Button>
            <Button variant="outline" size="sm" aria-label={t.cal.next} onClick={() => setMonth((m) => shiftMonth(m, 1))}><Icon name="chevron-right" size={14} /></Button>
          </span>
        </div>
        <table className="cal-grid" role="grid">
          <thead><tr>{t.cal.weekdays.map((d) => <th key={d} scope="col">{d}</th>)}</tr></thead>
          <tbody>
            {weeks.map((w, i) => (
              <tr key={i}>
                {w.map((day, j) => {
                  if (!day) return <td key={j} className="cal-out" />;
                  const tasks = days.get(day) ?? [];
                  const open = tasks.filter((x) => x.column !== "done").length;
                  const st = dayStatus(tasks);
                  const cls = ["cal-day", tasks.length ? `has-due due-${st}` : "", day === today ? "today" : "", day === picked ? "picked" : "",
                    open && day < today ? "late" : ""].filter(Boolean).join(" ");
                  return (
                    <td key={j}>
                      {/* v3 (Figma 15): the day shows a dot in its most pressing status and a count; the tasks are on the right */}
                      <button type="button" className={cls} aria-pressed={day === picked}
                              aria-label={`${fmtLongDate(day)}${tasks.length ? ` · ${t.cal.count(tasks.length)}` : ""}`}
                              onClick={() => setPicked(day)}>
                        <span className="cal-num">{Number(day.slice(8))}</span>
                        {tasks.length > 0 && <span className="cal-count"><i className={`sdot d-${DOT[st!]}`} aria-hidden="true" />{t.cal.short(tasks.length)}</span>}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="hint">{t.cal.legend}</p>
      </section>

      <aside className="cal-side">
        {picked && (
          <section className="card box cal-day-list" aria-label={fmtLongDate(picked)}>
            <h2>{fmtLongDate(picked)}</h2>
            <small className="cal-day-sub">{t.cal.count(list.length)}</small>
            {list.length ? list.map((x) => (
              <Link key={key(x)} className="cal-item" to={`/meetings/${x.meeting.meeting_id}?tab=tasks`}>
                <b>{x.title}</b>
                <span className="chips">{statusPill(x)}<DuePill deadline={x.deadline} done={x.column === "done"} /></span>
              </Link>
            )) : <Empty title={t.cal.nothing}>{t.cal.nothingSub}</Empty>}
          </section>
        )}
        {noDate > 0 && <div className="card cal-nodate">{t.cal.noDate(noDate)}</div>}
      </aside>
    </div>
  );
}
