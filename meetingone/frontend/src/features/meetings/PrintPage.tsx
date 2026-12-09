import { useEffect, useRef } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMeeting } from "@/api/meetings";
import { useSummary, useTasks } from "@/api/tasks";
import type { Task } from "@/api/types";
import { ErrorBox, Spinner } from "@/ui";
import { t } from "@/i18n";
import { day, dueDate, summaryPoints, tasksByPerson } from "./exportDoc";
import "@/styles/print.css";

/** Print view of the minutes (Print -> "Save as PDF"): the summary as bullet points and the tasks by person with
 *  their deadlines, nothing else. Same content and rules as the Markdown export (backend/services/export_md.py):
 *  rejected tasks left out, no confidence, unknowns shown as unknown, draft/demo banners.
 *  All text is rendered by React (escaped), never as raw HTML. */
export function PrintPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const meeting = useMeeting(id);
  const m = meeting.data;
  const done = m?.status === "done";
  const summary = useSummary(id, done);
  const tasks = useTasks(id, done);

  const loading = meeting.isLoading || (done && (summary.isLoading || tasks.isLoading));
  const error = meeting.error ?? summary.error ?? tasks.error;
  const auto = params.get("auto") !== "0";

  // open the print dialog once, after the content and the Vietnamese fonts are ready
  const printed = useRef(false);
  useEffect(() => {
    if (loading || error || !done || printed.current || !auto) return;
    printed.current = true;
    const go = () => typeof window.print === "function" && window.print();
    const fonts = (document as Document & { fonts?: { ready: Promise<unknown> } }).fonts;
    if (fonts?.ready) void fonts.ready.then(go); else go();
  }, [loading, error, done, auto]);

  if (error) return <main className="print-doc"><ErrorBox error={error} /></main>;
  if (loading || !m) return <main className="print-doc"><Spinner label={t.common.loading} /></main>;

  return (
    <>
      <div className="print-toolbar no-print">
        <Link to={`/meetings/${encodeURIComponent(id)}`} className="btn btn-outline btn-sm">← {t.common.back}</Link>
        <span className="hint">{t.export.printHint}</span>
        <button type="button" className="btn btn-dark btn-sm" onClick={() => window.print()} disabled={!done}>{t.export.print}</button>
      </div>
      <main className="print-doc">
        {/* The page margin is 0 in print so the browser has no room for its own header/footer (date, page title, the
            page link). These repeating empty header/footer rows give every printed page its top and bottom margin. */}
        <table className="print-frame">
          <thead><tr><td><div className="print-space" /></td></tr></thead>
          <tfoot><tr><td><div className="print-space" /></td></tr></tfoot>
          <tbody><tr><td>
            <h1>{t.export.docTitle}: {m.title || day(m.meeting_date)}</h1>
            <p className="print-date">{t.export.date}: {day(m.meeting_date)}</p>
            {m.review_state !== "confirmed" && <p className="print-banner warn">⚠️ {t.export.draftBanner}</p>}
            {(m.is_demo || m.simulated) && <p className="print-banner">🧪 {t.export.demoBanner}</p>}
            {!done ? <p className="hint">{t.export.notReady}</p> : (
              <>
                <section className="print-section">
                  <h2>{t.export.summary}</h2>
                  <Summary text={summary.data} />
                </section>
                <section className="print-section">
                  <h2>{t.export.tasks}</h2>
                  <People list={tasks.data?.tasks ?? []} />
                </section>
              </>
            )}
          </td></tr></tbody>
        </table>
      </main>
    </>
  );
}

function Summary({ text }: { text: string | null | undefined }) {
  const points = summaryPoints(text);
  if (!points.length) return <p className="hint"><em>{t.meeting.noSummary}</em></p>;
  return <ul className="print-points">{points.map((p, i) => <li key={i}>{p}</li>)}</ul>;
}

function Due({ task }: { task: Task }) {
  const date = dueDate(task.deadline);
  if (date) return <span className="print-due">{t.export.due}: {date}</span>;
  const said = task.deadline_text?.trim();
  return <span className="print-due none">{t.export.noDeadline}{said ? ` (${t.export.said} “${said}”)` : ""}</span>;
}

function People({ list }: { list: Task[] }) {
  const groups = tasksByPerson(list);
  if (!groups.length) return <p className="hint"><em>{t.tasks.none}</em></p>;
  return (
    <>
      {groups.map((g) => (
        <div key={g.name ?? "?"} className="print-person">
          <h3>{g.name ?? <em>{t.export.unknownAssignee}</em>} <span className="count">({g.tasks.length})</span></h3>
          <ul>
            {g.tasks.map((x) => <li key={x.task_id}><span className="print-task">{x.title}</span><Due task={x} /></li>)}
          </ul>
        </div>
      ))}
    </>
  );
}
