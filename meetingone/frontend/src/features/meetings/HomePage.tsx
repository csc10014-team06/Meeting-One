import { Link } from "react-router-dom";
import { PROCESSING, useMeetings } from "@/api/meetings";
import { useFlags, useMyTasks, useProjects } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { useViewAs } from "@/app/viewAs";
import { daysUntil, fmtDate, fmtDeadline, fmtLongDate, todayIso } from "@/lib/time";
import { Empty, ErrorBox, Icon, Pill, Spinner } from "@/ui";
import { t } from "@/i18n";
import { WorkPill } from "@/features/tasks/TaskManagerPage";
import { Pbar } from "@/features/projects/ProjectsPage";
import { meetingLink, statusInfo } from "./common";
import { FaqSection } from "./FaqSection";

function Stat({ label, value, link, to, icon, bg, col }: { label: string; value: number; link: string; to?: string; icon: string; bg: string; col: string }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {to ? <Link className="stat-link" to={to}>{link}</Link> : <span className="stat-note">{link}</span>}
      <span className="icon-chip" style={{ background: bg, color: col }}><Icon name={icon} size={18} /></span>
    </div>
  );
}

/** 02 · Home (v2): stats, my projects, my tasks due soon, recent meetings. A host sees flags and meetings to
 *  confirm; a participant (or "View as participant") sees the flags they sent and meetings processing. */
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
  const soon = [...mine.filter((x) => x.column !== "done")].sort((a, b) => (a.deadline ?? "9").localeCompare(b.deadline ?? "9")).slice(0, 5);
  const toConfirm = all.filter((m) => m.my_role === "host" && (m.status === "awaiting_speakers" || m.review_state === "in_review"));
  const host = view === "host";
  const nFlags = flags.data?.items.length ?? 0;
  const myFlags = tasks.data?.counts.flagged ?? 0;
  const processing = all.filter((m) => PROCESSING.includes(m.status)).length;
  const projs = projects.data?.items ?? [];
  const recent = all.slice(0, 5);

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.home.hello(me.display_name)}</h1>
          <p>{fmtLongDate(todayIso())}</p>
        </div>
        <Link className="btn btn-dark" to="/meetings/new" style={{ padding: "12px 18px", borderRadius: 14 }}><Icon name="plus" size={16} /> {t.home.newMeeting}</Link>
      </header>

      <section className="stats" aria-label={t.home.myMeetings}>
        <Stat label={t.home.dueWeek} value={dueWeek} link={t.home2.openTm} to="/tasks" icon="kanban" bg="var(--highlight)" col="var(--ink-900)" />
        {host ? <>
          <Stat label={t.home2.flagsToResolve} value={nFlags} link={nFlags ? t.home2.resolveFlags : t.home2.nothingResolve} to={nFlags ? "/flags" : undefined}
                icon="flag" bg="var(--danger-tint)" col="var(--danger)" />
          <Stat label={t.home.toConfirm} value={toConfirm.length} link={toConfirm.length ? `${t.home.reviewGo} →` : t.home2.allConfirmed}
                to={toConfirm[0] ? meetingLink(toConfirm[0]) : undefined} icon="check" bg="var(--info-tint)" col="var(--info)" />
        </> : <>
          <Stat label={t.home2.flagsSent} value={myFlags} link={myFlags ? t.home2.waitingHost : t.home2.noOpenFlags} icon="flag" bg="var(--danger-tint)" col="var(--danger)" />
          <Stat label={t.home2.processingN} value={processing} link={t.home2.autoUpdate} icon="wave" bg="var(--info-tint)" col="var(--info)" />
        </>}
      </section>

      <div className="two-col">
        <section className="card box" aria-labelledby="hp">
          <h2 id="hp">{t.home2.projects} <Link className="lnk" to="/projects">{t.home2.allProjects}</Link></h2>
          {projects.isLoading ? <Spinner label={t.common.loading} />
            : projs.length ? projs.map((p) => (
              <Link key={p.project_id} className="list-row" to={`/projects/${p.project_id}`} style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
                <span style={{ display: "flex", justifyContent: "space-between", gap: 10, alignItems: "center" }}>
                  <span><span className="t">{p.name}</span><small>{t.home2.members(p.members.length, p.stats.meetings)}</small></span>
                  <span className="chips">
                    <Pill>{t.projects.open(p.stats.open)}</Pill>
                    {p.stats.flagged > 0 && <Pill tone="danger">{t.projects.flags(p.stats.flagged)}</Pill>}
                  </span>
                </span>
                <span className="prow"><Pbar pct={p.stats.progress} /> {Math.round(p.stats.progress * 100)}%</span>
              </Link>
            )) : <Empty title={t.home2.noProjects}>{t.home2.noProjectsSub}</Empty>}
        </section>
        <section className="card box" aria-labelledby="hd">
          <h2 id="hd">{t.home.dueSoon} <Link className="lnk" to="/tasks?view=calendar">{t.home2.taskManager}</Link></h2>
          {soon.length ? soon.map((x) => {
            const late = x.column !== "flagged" && !!x.deadline && daysUntil(x.deadline) < 0;
            return (
              <Link key={`${x.meeting.meeting_id}/${x.task_id}`} className="list-row" to="/tasks">
                <span>
                  <span className="t">{x.title}</span>
                  <small className={late ? "bad" : ""}>
                    {x.project?.name ?? x.meeting.title ?? x.meeting.meeting_id} · {late ? t.home2.overdue : x.deadline ? t.home.dueOn(fmtDeadline(x.deadline)) : t.myTasks.noDate}
                  </small>
                </span>
                <WorkPill status={x.column} />
              </Link>
            );
          }) : <Empty title={t.home2.nothingDue}>{t.home2.caughtUp}</Empty>}
        </section>
      </div>

      <section className="card box" aria-labelledby="hm">
        <h2 id="hm">{t.home2.recent}</h2>
        {meetings.isLoading ? <Spinner label={t.common.loading} /> : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
          : !recent.length ? <Empty title={t.home.noMeetings}>{t.home.noMeetingsSub}</Empty>
          : recent.map((m) => {
            const [label, tone] = statusInfo(m);
            return (
              <Link key={m.meeting_id} className="list-row" to={meetingLink(m)}>
                <span className="row-main">
                  <span className={`day pill p-${tone}`}>{Number(m.meeting_date?.slice(8, 10)) || "–"}</span>
                  <span>
                    <span className="t">{m.title || m.audio?.file_name || m.meeting_id}</span>
                    <small>
                      {m.project?.name ? `${m.project.name} · ` : ""}{fmtDate(m.meeting_date)} · {m.my_role === "host" ? t.common.host : t.common.member}
                      {m.is_demo ? ` · ${t.common.demoLabel}` : ""}
                    </small>
                  </span>
                </span>
                <Pill tone={tone}>{label}</Pill>
              </Link>
            );
          })}
      </section>

      <FaqSection />
    </>
  );
}
