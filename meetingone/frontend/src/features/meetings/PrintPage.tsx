import { useEffect, useRef } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useMeeting, useTranscript } from "@/api/meetings";
import { useSummary, useTasks } from "@/api/tasks";
import { parseInclude } from "@/api/export";
import type { Meeting, Task, Transcript } from "@/api/types";
import { ErrorBox, Spinner } from "@/ui";
import { t } from "@/i18n";
import "@/styles/print.css";

/** "HH:MM:SS" from ms, like the Markdown export (always with hours, so a printed list lines up). */
export function clock(ms: number | null | undefined): string {
  const s = Math.floor(Math.max(0, ms ?? 0) / 1000);
  return [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((n) => String(n).padStart(2, "0")).join(":");
}

/** ISO time -> "YYYY-MM-DD HH:MM" in the browser's time zone. */
export function stamp(iso: string | null | undefined, now?: Date): string {
  const d = now ?? (iso ? new Date(iso) : null);
  if (!d || Number.isNaN(d.getTime())) return "—";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** D10 deadline; unknown -> "—" plus the words that were said, never a guess. */
export function deadlineText(task: Pick<Task, "deadline" | "deadline_text">): string {
  const said = task.deadline_text?.trim();
  if (task.deadline) return said ? `${task.deadline.replace("T", " ")} (${said})` : task.deadline.replace("T", " ");
  return said ? `— (“${said}”)` : "—";
}

/** Print view of the minutes (Print -> "Save as PDF"). Same content and rules as the Markdown export
 * (backend/services/export_md.py): rejected tasks left out, no confidence, unknowns shown as unknown, draft/demo banners.
 * All text is rendered by React (escaped), never as raw HTML. */
export function PrintPage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const sections = parseInclude(params.get("include"));
  const meeting = useMeeting(id);
  const m = meeting.data;
  const done = m?.status === "done";
  const hasTranscript = !!m && ["awaiting_speakers", "summarizing", "done"].includes(m.status);
  const transcript = useTranscript(id, hasTranscript);
  const summary = useSummary(id, done && sections.includes("summary"));
  const tasks = useTasks(id, done && sections.includes("tasks"));

  const shown = sections.filter((s) => (s === "transcript" ? hasTranscript : done));
  const loading = meeting.isLoading || (hasTranscript && transcript.isLoading)
    || (shown.includes("summary") && summary.isLoading) || (shown.includes("tasks") && tasks.isLoading);
  const error = meeting.error ?? transcript.error ?? summary.error ?? tasks.error;

  // open the print dialog once, after the content and the Vietnamese fonts are ready
  const printed = useRef(false);
  useEffect(() => {
    if (loading || error || !m || printed.current || params.get("auto") === "0") return;
    printed.current = true;
    const go = () => typeof window.print === "function" && window.print();
    const fonts = (document as Document & { fonts?: { ready: Promise<unknown> } }).fonts;
    if (fonts?.ready) void fonts.ready.then(go); else go();
  }, [loading, error, m, params]);

  if (error) return <main className="print-doc"><ErrorBox error={error} /></main>;
  if (loading || !m) return <main className="print-doc"><Spinner label={t.common.loading} /></main>;

  let n = 0;
  return (
    <>
      <div className="print-toolbar no-print">
        <Link to={`/meetings/${encodeURIComponent(id)}`} className="btn btn-outline btn-sm">← {t.common.back}</Link>
        <span className="hint">{t.export.printHint}</span>
        <button type="button" className="btn btn-dark btn-sm" onClick={() => window.print()}>{t.export.print}</button>
      </div>
      <main className="print-doc">
        <h1>{t.export.docTitle}: {m.title || m.meeting_date}</h1>
        {m.review_state !== "confirmed" && <p className="print-banner warn">⚠️ {t.export.draftBanner}</p>}
        {(m.is_demo || m.simulated) && <p className="print-banner">🧪 {t.export.demoBanner}</p>}
        <Header m={m} />
        {shown.includes("summary") && <Section n={++n} title={t.meeting.tabs.summary}><Summary text={summary.data} /></Section>}
        {shown.includes("tasks") && (() => {
          const list = (tasks.data?.tasks ?? []).filter((x) => x.status !== "rejected");
          return <Section n={++n} title={`${t.meeting.tabs.tasks} (${list.length})`}><Tasks list={list} transcript={transcript.data} /></Section>;
        })()}
        {shown.includes("transcript") && <Section n={++n} title={t.meeting.tabs.transcript}><Lines transcript={transcript.data} /></Section>}
      </main>
    </>
  );
}

function Header({ m }: { m: Meeting }) {
  const rows: [string, string][] = [[t.export.date, m.meeting_date ?? "—"]];
  if (m.audio?.duration_ms) rows.push([t.export.duration, clock(m.audio.duration_ms)]);
  rows.push([t.export.host, m.host?.display_name ?? "—"]);
  rows.push([t.export.participants, m.participants.map((p) => p.display_name).join(", ") || "—"]);
  if (m.guests.length) rows.push([t.export.guests, m.guests.map((g) => g.display_name).join(", ")]);
  if (m.project) rows.push([t.export.project, m.project.name]);
  rows.push([t.export.status, m.review_state === "confirmed"
    ? t.export.confirmed(m.host?.display_name ?? "—", stamp(m.confirmed_at)) : t.export.inReview]);
  rows.push([t.export.exported, stamp(null, new Date())]);
  return (
    <table className="print-meta"><tbody>
      {rows.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}
    </tbody></table>
  );
}

function Section({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return <section className="print-section"><h2>{n}. {title}</h2>{children}</section>;
}

function Summary({ text }: { text: string | null | undefined }) {
  const paras = (text ?? "").trim().split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  if (!paras.length) return <p className="hint"><em>{t.meeting.noSummary}</em></p>;
  return <>{paras.map((p, i) => <p key={i} style={{ whiteSpace: "pre-line" }}>{p}</p>)}</>;
}

function speakerNamer(transcript?: Transcript) {
  const names = Object.fromEntries((transcript?.speakers ?? []).map((s) => [s.speaker_id, s.display_name]));
  return (sid?: string | null) => (sid && names[sid]) || (sid ? `${t.export.unknownSpeaker} (${sid})` : t.export.unknownSpeaker);
}

function Tasks({ list, transcript }: { list: Task[]; transcript?: Transcript }) {
  const name = speakerNamer(transcript);
  if (!list.length) return <p className="hint"><em>{t.tasks.none}</em></p>;
  return (
    <>
      <table className="print-tasks">
        <thead><tr><th>#</th><th>{t.cols.task}</th><th>{t.cols.assignee}</th><th>{t.cols.deadline}</th><th>{t.cols.status}</th></tr></thead>
        <tbody>
          {list.map((x, i) => (
            <tr key={x.task_id}>
              <td>{i + 1}</td>
              <td>{x.title}</td>
              <td>{x.assignees.length
                ? x.assignees.map((a, k) => <span key={k}>{k > 0 && ", "}{a.display_name ?? <em>{t.export.unknownAssignee}</em>}</span>)
                : <em>{t.export.unknownAssignee}</em>}</td>
              <td>{deadlineText(x)}</td>
              <td>{t.tasks[x.status]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>{t.tasks.evidence}</h3>
      {list.map((x, i) => (
        <div key={x.task_id} className="print-evidence">
          <p><strong>{i + 1}. {x.title}</strong></p>
          <ul>
            {x.evidence.length ? x.evidence.map((e, j) => (
              <li key={j}>
                <span className="mono">[{e.start_ms != null ? `${clock(e.start_ms)} · ` : ""}{e.segment_id}{e.speaker_id ? ` · ${name(e.speaker_id)}` : ""}]</span>{" "}
                “{e.quote}”
              </li>
            )) : <li>{t.export.noEvidence}</li>}
          </ul>
        </div>
      ))}
    </>
  );
}

function Lines({ transcript }: { transcript?: Transcript }) {
  const name = speakerNamer(transcript);
  const segs = transcript?.segments ?? [];
  if (!segs.length) return <p className="hint"><em>{t.meeting.noTranscript}</em></p>;
  return (
    <div className="print-transcript">
      {segs.map((g) => (
        <p key={g.segment_id}><strong><span className="mono">[{clock(g.start_ms)}]</span> {name(g.speaker_id)}:</strong> {g.text}</p>
      ))}
    </div>
  );
}
