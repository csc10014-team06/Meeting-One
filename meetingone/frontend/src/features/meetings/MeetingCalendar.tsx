import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { fmtLongDate, fmtShort, todayIso } from "@/lib/time";
import { Icon } from "@/ui";
import { t } from "@/i18n";
import { byDay, type Month, monthGrid, monthOf, shiftMonth } from "./monthGrid";

/** One entry on the calendar: a meeting today, or (D20 plan 1) a planned meeting. `date` is local YYYY-MM-DD. */
export type CalMeeting = { id: string; date: string; title: string; to: string; sub?: string };

/** Home: a month of meetings (Monday first). A day with meetings has a dot (blue from today on, grey before).
 *  Below the grid: the next upcoming meetings, or the meetings of the day the user picked. */
export function MeetingCalendar({ items }: { items: CalMeeting[] }) {
  const today = todayIso();
  const [month, setMonth] = useState<Month>(() => monthOf(today));
  const [picked, setPicked] = useState<string | null>(null);
  const days = useMemo(() => byDay(items), [items]);
  const upcoming = useMemo(
    () => items.filter((x) => x.date.slice(0, 10) >= today).sort((a, b) => a.date.localeCompare(b.date)).slice(0, 5),
    [items, today],
  );
  const title = new Date(month.year, month.month, 1).toLocaleDateString(t.home3.locale, { month: "long", year: "numeric" });
  const list = picked ? days.get(picked) ?? [] : upcoming;
  const go = (by: number) => { setMonth((m) => shiftMonth(m, by)); setPicked(null); };
  return (
    <section className="card box mcal" aria-labelledby="mcal-h">
      <div className="mcal-head">
        <h2 id="mcal-h">{t.home3.calendar}</h2>
        <div className="mcal-nav">
          <button type="button" className="mcal-btn" aria-label={t.home3.prev} onClick={() => go(-1)}><Icon name="chevron-left" size={14} /></button>
          <button type="button" className="mcal-btn" onClick={() => { setMonth(monthOf(today)); setPicked(null); }}>{t.home3.today}</button>
          <button type="button" className="mcal-btn" aria-label={t.home3.next} onClick={() => go(1)}><Icon name="chevron-right" size={14} /></button>
        </div>
      </div>
      <div className="mcal-month" aria-live="polite">{title}</div>
      <table className="mcal-grid">
        <thead><tr>{t.home3.weekdays.map((w) => <th key={w} scope="col">{w}</th>)}</tr></thead>
        <tbody>
          {monthGrid(month).map((week, i) => (
            <tr key={i}>
              {week.map((d, j) => {
                if (!d) return <td key={j} />;
                const n = days.get(d)?.length ?? 0;
                const cls = ["mcal-day", d === today ? "today" : "", picked === d ? "picked" : "", n ? (d >= today ? "has up" : "has") : ""].join(" ");
                return (
                  <td key={j}>
                    <button type="button" className={cls} aria-pressed={picked === d}
                            aria-label={n ? `${fmtLongDate(d)} · ${t.home3.count(n)}` : fmtLongDate(d)}
                            onClick={() => setPicked(picked === d ? null : d)}>
                      <span>{Number(d.slice(8, 10))}</span>
                      {n > 0 && <i className="mcal-dot" aria-hidden="true" />}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mcal-list" aria-label={picked ? fmtLongDate(picked) : t.home3.upcoming} role="region">
        <div className="mcal-list-head">
          <h3>{picked ? fmtLongDate(picked) : t.home3.upcoming}</h3>
          {picked && <button type="button" className="link-btn" onClick={() => setPicked(null)}>{t.home3.showUpcoming}</button>}
        </div>
        {list.length ? (
          <ul>
            {list.map((x) => (
              <li key={x.id}>
                <Link className="mcal-item" to={x.to}>
                  <span className="mcal-when">{fmtShort(x.date)}</span>
                  <span className="mcal-t"><b>{x.title}</b>{x.sub && <small>{x.sub}</small>}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : <p className="hint">{picked ? t.home3.nothingOnDay : t.home3.noUpcoming}</p>}
      </div>
    </section>
  );
}
