import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { PROCESSING, useMeetings } from "@/api/meetings";
import { useProjects } from "@/api/work";
import type { Meeting, Project } from "@/api/types";
import { useUser } from "@/app/AuthProvider";
import { useViewAs } from "@/app/viewAs";
import { fmtDate, fmtLongDate, fmtShort, todayIso } from "@/lib/time";
import { Badge, Empty, ErrorBox, Icon, Spinner, type Tone } from "@/ui";
import { t } from "@/i18n";
import { meetingLink, statusInfo } from "./common";
import { type CalMeeting, MeetingCalendar } from "./MeetingCalendar";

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

const meetingName = (m: Meeting) => m.title || m.audio?.file_name || m.meeting_id;
const newestFirst = (a: Meeting, b: Meeting) => (b.meeting_date ?? "").localeCompare(a.meeting_date ?? "") || b.created_at.localeCompare(a.created_at);
/** Projects with the most recent meeting first; projects without meetings last, by name. */
export const byRecent = (a: Project, b: Project) =>
  (b.stats.last_meeting_date ?? "").localeCompare(a.stats.last_meeting_date ?? "") || a.name.localeCompare(b.name);

/** One meeting inside an open project: day, title, date, status. */
function MeetingLine({ m }: { m: Meeting }) {
  const [label, tone] = statusInfo(m);
  return (
    <li>
      <Link className="hp-meeting" to={meetingLink(m)}>
        <span className="day">{Number(m.meeting_date?.slice(8, 10)) || "–"}</span>
        <span className="hp-mt"><b>{meetingName(m)}</b><small>{fmtDate(m.meeting_date)} · {m.my_role === "host" ? t.common.host : t.common.member}</small></span>
        <Badge tone={tone}>{label}</Badge>
      </Link>
    </li>
  );
}

/** A project row: the arrow opens its meetings in place; the name opens the project page. `project` is null for the
 *  group of meetings that are in no project. */
export function ProjectRow({ project, meetings, open, onToggle }: {
  project: Project | null; meetings: Meeting[]; open: boolean; onToggle: () => void;
}) {
  const name = project?.name ?? t.home3.noProject;
  const id = `hp-p-${project?.project_id ?? "none"}`;
  const more = project ? project.stats.meetings - meetings.length : 0;
  return (
    <div className={`hp-proj ${open ? "open" : ""}`}>
      <div className="hp-proj-row">
        <button type="button" className="hp-toggle" aria-expanded={open} aria-controls={id}
                aria-label={open ? t.home3.hideMeetings(name) : t.home3.showMeetings(name)} onClick={onToggle}>
          <Icon name={open ? "chevron-up" : "chevron-down"} size={16} />
        </button>
        {project ? (
          <Link className="hp-proj-main" to={`/projects/${project.project_id}`}>
            <b>{project.name}</b>
            <small>
              {t.v3.membersMeetings(project.members.length, project.stats.meetings)}
              {project.stats.last_meeting_date ? ` · ${t.projects.lastMeeting(fmtShort(project.stats.last_meeting_date))}` : ""}
            </small>
          </Link>
        ) : (
          <button type="button" className="hp-proj-main" aria-expanded={open} onClick={onToggle}>
            <b>{name}</b><small>{t.home3.meetingsN(meetings.length)}</small>
          </button>
        )}
        {project && project.stats.flagged > 0 && <Badge tone="danger">{t.projects.flags(project.stats.flagged)}</Badge>}
      </div>
      {open && (
        <div id={id} className="hp-proj-meetings">
          {meetings.length ? <ul>{meetings.map((m) => <MeetingLine key={m.meeting_id} m={m} />)}</ul>
            : <p className="hint">{t.home3.noProjectMeetings}</p>}
          {more > 0 && project && <Link className="lnk-quiet" to={`/projects/${project.project_id}?tab=meetings`}>{t.home3.seeAll(project.stats.meetings)}</Link>}
        </div>
      )}
    </div>
  );
}

const MAX_PROJECTS = 8;

/** 01 · Home (meeting-first, D20): greeting; on the left the meetings to confirm / processing cards and recent projects
 *  (each opens its meetings in place, the name opens the project page); on the right, from the top, a month calendar
 *  of meetings. The FAQ is at /help. */
export function HomePage() {
  const me = useUser();
  const view = useViewAs();
  const meetings = useMeetings(100);
  const projects = useProjects(false);
  const [open, setOpen] = useState<Set<number | "none">>(new Set());
  const toggle = (k: number | "none") => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  const all = meetings.data?.items ?? [];
  const toConfirm = all.filter((m) => m.my_role === "host" && (m.status === "awaiting_speakers" || m.review_state === "in_review"));
  const processing = all.filter((m) => PROCESSING.includes(m.status)).length;
  const first = toConfirm[0];
  const projs = [...(projects.data?.items ?? [])].sort(byRecent).slice(0, MAX_PROJECTS);
  const inProject = (pid: number) => all.filter((m) => m.project?.project_id === pid).sort(newestFirst);
  const loose = all.filter((m) => !m.project).sort(newestFirst);
  const cal: CalMeeting[] = all.filter((m) => m.meeting_date).map((m) => ({
    id: m.meeting_id, date: m.meeting_date!, title: meetingName(m), to: meetingLink(m), sub: m.project?.name,
  }));

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title" style={{ fontSize: 28, lineHeight: "34px" }}>{t.home.hello(me.display_name)}</h1>
          <p>{fmtLongDate(todayIso())}</p>
        </div>
      </header>

      <div className="home-grid">
        <div className="home-main">
          <section className="kpis" aria-label={t.home.myMeetings}>
            {view === "host" && (
              <Kpi label={t.home.toConfirm} value={toConfirm.length} tone="info" to={first ? meetingLink(first) : undefined}
                   note={first ? t.v3.reviewNext(meetingName(first)) : t.v3.noReview} />
            )}
            <Kpi label={t.home2.processingN} value={processing} tone="warning" note={t.home2.autoUpdate} />
          </section>

          <section className="card box" aria-labelledby="hp">
            <h2 id="hp">{t.home3.recentProjects} <Link className="lnk" to="/projects">{t.home2.allProjects}</Link></h2>
            {projects.isLoading || meetings.isLoading ? <Spinner label={t.common.loading} />
              : projects.isError ? <ErrorBox error={projects.error} onRetry={() => projects.refetch()} />
              : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
              : !projs.length && !loose.length ? <Empty title={t.home2.noProjects}>{t.home2.noProjectsSub}</Empty>
              : (
                <div className="hp-projects">
                  {projs.map((p) => (
                    <ProjectRow key={p.project_id} project={p} meetings={inProject(p.project_id)}
                                open={open.has(p.project_id)} onToggle={() => toggle(p.project_id)} />
                  ))}
                  {loose.length > 0 && <ProjectRow project={null} meetings={loose} open={open.has("none")} onToggle={() => toggle("none")} />}
                </div>
              )}
          </section>
        </div>
        <MeetingCalendar items={cal} />
      </div>
    </>
  );
}
