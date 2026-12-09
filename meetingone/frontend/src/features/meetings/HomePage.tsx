import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { PROCESSING, useMeetings } from "@/api/meetings";
import { useFlags, useMyTasks, useProjects } from "@/api/work";
import type { MyTask } from "@/api/types";
import { useUser } from "@/app/AuthProvider";
import { useViewAs } from "@/app/viewAs";
import { daysUntil, fmtDeadline, fmtLongDate, todayIso } from "@/lib/time";
import { Empty, ErrorBox, Spinner, type Tone } from "@/ui";
import { t } from "@/i18n";
import { Pbar } from "@/features/projects/ProjectsPage";
import { meetingLink } from "./common";
import { MeetingRow } from "./MeetingsPage";

/** v3 KPI card: label, big number, and one quiet line with a coloured dot (a link when there is somewhere to go). */
function Kpi({ label, value, note, tone, to }: { label: string; value: number; note: ReactNode; tone: Tone | "rec"; to?: string }) {
  const body = (
    <>
      <span className="kpi-label">{label}</span>
      <span className="kpi-row">
        <span className="kpi-value">{value}</span>
        <span className="kpi-note"><i className={`sdot d-${tone}`} aria-hidden="true" />{note}</span>
      </span>
    </>
  );
  return to ? <Link className="kpi" to={to}>{body}</Link> : <div className="kpi">{body}</div>;
}

const DUE_TONE: Record<string, Tone> = { todo: "warning", in_progress: "info", flagged: "danger", done: "success" };

/** One "due soon" row: dot by status, title over project, due text on the right (amber today, red overdue). */
function DueRow({ x }: { x: MyTask }) {
  const d = x.deadline ? daysUntil(x.deadline) : null;
  const late = x.column !== "flagged" && d !== null && d < 0;
  const when = !x.deadline ? t.myTasks.noDate
    : d === 0 ? `${t.cal.today}${x.deadline.endsWith("23:59") ? "" : ` · ${x.deadline.slice(11, 16)}`}`
    : late ? `${fmtDeadline(x.deadline)} · ${t.home2.overdue}` : fmtDeadline(x.deadline);
  return (
    <Link className="due-row" to="/tasks">
      <i className={`sdot d-${d === 0 ? "warning" : DUE_TONE[x.column] ?? "neutral"}`} aria-hidden="true" />
      <span className="main-t">
        <b>{x.title}</b>
        <small>{x.project?.name ?? x.meeting.title ?? x.meeting.meeting_id}</small>
      </span>
      <span className={`when ${late ? "late" : d === 0 ? "soon" : ""}`}>{when}</span>
    </Link>
  );
}

/** 01 · Home (v3 "Tinh gọn"): greeting, three KPI cards, due soon + recent meetings side by side, active projects.
 *  A host sees meetings to confirm and flags to resolve; a participant (or "View as participant") sees the flags
 *  they sent and meetings still processing. The FAQ moved to /help (sidebar footer). */
export function HomePage() {
  const me = useUser();
  const view = useViewAs();
  const meetings = useMeetings(50);
  const tasks = useMyTasks();
  const projects = useProjects(false);
  const flags = useFlags();
  const all = meetings.data?.items ?? [];
  const mine = tasks.data?.items ?? [];
  const open = mine.filter((x) => x.column === "todo" || x.column === "in_progress");
  const dueWeek = open.filter((x) => x.deadline && daysUntil(x.deadline) <= 7).length;
  const dueToday = open.filter((x) => x.deadline && daysUntil(x.deadline) === 0).length;
  const soon = [...mine.filter((x) => x.column !== "done")].sort((a, b) => (a.deadline ?? "9").localeCompare(b.deadline ?? "9")).slice(0, 4);
  const toConfirm = all.filter((m) => m.my_role === "host" && (m.status === "awaiting_speakers" || m.review_state === "in_review"));
  const host = view === "host";
  const nFlags = flags.data?.items.length ?? 0;
  const myFlags = tasks.data?.counts.flagged ?? 0;
  const processing = all.filter((m) => PROCESSING.includes(m.status)).length;
  const projs = projects.data?.items ?? [];
  const recent = all.slice(0, 4);
  const first = toConfirm[0];

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title" style={{ fontSize: 28, lineHeight: "34px" }}>{t.home.hello(me.display_name)}</h1>
          <p>{fmtLongDate(todayIso())}</p>
        </div>
      </header>

      <section className="kpis" aria-label={t.home.myMeetings}>
        <Kpi label={t.home.dueWeek} value={dueWeek} tone="warning" to="/tasks"
             note={dueToday ? t.v3.dueToday(dueToday) : t.v3.noneToday} />
        {host ? <>
          <Kpi label={t.home.toConfirm} value={toConfirm.length} tone="info" to={first ? meetingLink(first) : undefined}
               note={first ? t.v3.reviewNext(first.title || first.meeting_id) : t.v3.noReview} />
          <Kpi label={t.home2.flagsToResolve} value={nFlags} tone="rec" to="/flags" note={nFlags ? t.v3.hostReply : t.v3.noFlags} />
        </> : <>
          <Kpi label={t.home2.flagsSent} value={myFlags} tone="rec" to="/tasks" note={myFlags ? t.home2.waitingHost : t.home2.noOpenFlags} />
          <Kpi label={t.home2.processingN} value={processing} tone="info" note={t.home2.autoUpdate} />
        </>}
      </section>

      <div className="core-grid">
        <section className="card box" aria-labelledby="hd">
          <h2 id="hd">{t.home.dueSoon} <Link className="lnk" to="/tasks">{t.home2.taskManager}</Link></h2>
          {tasks.isLoading ? <Spinner label={t.common.loading} />
            : soon.length ? soon.map((x) => <DueRow key={`${x.meeting.meeting_id}/${x.task_id}`} x={x} />)
            : <Empty title={t.home2.nothingDue}>{t.home2.caughtUp}</Empty>}
        </section>
        <section className="card box" aria-labelledby="hm">
          <h2 id="hm">{t.home2.recent} <Link className="lnk" to="/meetings">{t.v3.allMeetings}</Link></h2>
          {meetings.isLoading ? <Spinner label={t.common.loading} /> : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
            : !recent.length ? <Empty title={t.home.noMeetings}>{t.home.noMeetingsSub}</Empty>
            : recent.map((m) => <MeetingRow key={m.meeting_id} m={m} />)}
        </section>
      </div>

      <section aria-labelledby="hp" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="strip-head">
          <h2 id="hp">{t.v3.activeProjects}</h2>
          <Link className="lnk-quiet" to="/projects">{t.home2.allProjects}</Link>
        </div>
        {projects.isLoading ? <Spinner label={t.common.loading} />
          : projs.length ? (
            <div className="proj-strip">
              {projs.slice(0, 3).map((p) => (
                <Link key={p.project_id} className="proj-card" to={`/projects/${p.project_id}`}>
                  <span className="top"><b>{p.name}</b><span>{t.v3.openN(p.stats.open)}</span></span>
                  <small>{t.v3.membersMeetings(p.members.length, p.stats.meetings)}</small>
                  <span className="prow"><Pbar pct={p.stats.progress} /> {Math.round(p.stats.progress * 100)}%</span>
                </Link>
              ))}
            </div>
          ) : <div className="card box"><Empty title={t.home2.noProjects}>{t.home2.noProjectsSub}</Empty></div>}
      </section>
    </>
  );
}
