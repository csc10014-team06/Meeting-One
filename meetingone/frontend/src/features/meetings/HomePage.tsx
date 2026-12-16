import { useState } from "react";
import { Link } from "react-router-dom";
import { PROCESSING, useMeetings } from "@/api/meetings";
import { useFlags, useMyTasks, useProjects } from "@/api/work";
import type { Meeting, Project } from "@/api/types";
import { useUser } from "@/app/AuthProvider";
import { useViewAs } from "@/app/viewAs";
import { fmtDate, fmtLongDate, fmtShort, todayIso } from "@/lib/time";
import { Avatar, Badge, Empty, ErrorBox, Icon, Spinner } from "@/ui";
import { t } from "@/i18n";
import { meetingLink, statusInfo } from "./common";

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

/** 01 · Home dashboard: next meeting and pending work above the pinned-project list and selected-project details. */
export function HomePage() {
  const me = useUser();
  const view = useViewAs();
  const meetings = useMeetings(100);
  const projects = useProjects(false);
  const myTasks = useMyTasks();
  const flags = useFlags();
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null);

  const all = meetings.data?.items ?? [];
  const today = todayIso();
  const projs = [...(projects.data?.items ?? [])].sort(byRecent).slice(0, 5);
  const selectedProject = projs.find((p) => p.project_id === selectedProjectId) ?? null;
  const nextMeeting = all
    .filter((m) => !!m.meeting_date && m.meeting_date.slice(0, 10) >= today && !PROCESSING.includes(m.status))
    .sort((a, b) => (a.meeting_date ?? "").localeCompare(b.meeting_date ?? ""))[0];
  const projectMeetings = (projectId: number) => all.filter((m) => m.project?.project_id === projectId)
    .sort((a, b) => (a.meeting_date ?? "").localeCompare(b.meeting_date ?? ""));
  const speakersMeeting = all.find((m) => view === "host" && m.status === "awaiting_speakers");
  const reviewMeeting = all.find((m) => view === "host" && m.status === "done" && m.review_state === "in_review");
  const processingCount = all.filter((m) => PROCESSING.includes(m.status)).length;
  const inbox = [
    ...(speakersMeeting ? [{ key: "speakers", label: t.redesign.assignSpeakers, detail: meetingName(speakersMeeting), count: speakersMeeting.participants.length || 1, to: meetingLink(speakersMeeting), tone: "rec" }] : []),
    ...(reviewMeeting ? [{ key: "review", label: t.redesign.reviewMeeting, detail: meetingName(reviewMeeting), count: reviewMeeting.task_counts?.draft ?? reviewMeeting.task_counts?.total ?? 1, to: meetingLink(reviewMeeting), tone: "info" }] : []),
    ...(view === "host" && (flags.data?.items.length ?? 0) > 0 ? [{ key: "flags", label: t.redesign.resolveFlags, detail: t.nav2.flags, count: flags.data!.items.length, to: "/flags", tone: "success" }] : []),
    ...((myTasks.data?.items.length ?? 0) > 0 ? [{ key: "tasks", label: t.redesign.openTasks, detail: `${myTasks.data!.items.length} ${t.redesign.tasks}`, count: myTasks.data!.items.length, to: "/tasks", tone: "warning" }] : []),
    ...(processingCount > 0 ? [{ key: "processing", label: t.redesign.processing, detail: t.home2.autoUpdate, count: processingCount, to: "/meetings", tone: "info" }] : []),
  ].slice(0, 4);
  const inboxCount = inbox.reduce((total, item) => total + item.count, 0);

  return (
    <div className="home-dashboard">
      <header className="home-heading">
        <h1 className="page-title">{t.home.hello(me.display_name)}</h1>
        <p>{fmtLongDate(today)} · {all.length} {t.redesign.meeting} · {myTasks.data?.items.length ?? 0} {t.redesign.tasks}</p>
      </header>

      <div className="home-panels">
        <section className="home-next" aria-label={t.redesign.nextMeeting}>
          <div className="home-next-main">
            <span className="home-eyebrow">● {nextMeeting ? `${t.home3.upcoming} · ${nextMeeting.project?.name ?? t.home3.noProject}` : t.redesign.nextMeeting}</span>
            <h2>{nextMeeting ? meetingName(nextMeeting) : t.redesign.noMeeting}</h2>
            <p>{nextMeeting?.meeting_date ? fmtLongDate(nextMeeting.meeting_date) : t.home3.noUpcoming}</p>
            {nextMeeting && <div className="home-actions">
              <Link className="home-action" to={meetingLink(nextMeeting)}>{t.redesign.openMeeting}<Icon name="chevron-right" size={13} /></Link>
              <Link className="home-action soft" to="/meetings">{t.meeting.crumb}</Link>
            </div>}
          </div>
          <div className="home-countdown">
            {nextMeeting?.meeting_date ? Number(nextMeeting.meeting_date.slice(8, 10)) : "—"}
            <small>{nextMeeting?.meeting_date ? fmtDate(nextMeeting.meeting_date) : t.home3.upcoming}</small>
          </div>
        </section>

        <section className="task-inbox" aria-labelledby="home-inbox-title">
          <h2 id="home-inbox-title"><b>{inboxCount}</b>{t.redesign.waiting}</h2>
          {inbox.length ? <ul className="task-inbox-list">{inbox.map((item) => (
            <li key={item.key}><Link to={item.to}>
              <i className={`inbox-dot d-${item.tone}`} />
              <span className="inbox-text"><b>{item.label}</b> · {item.detail}</span>
              <span className="inbox-count">{item.count} <Icon name="chevron-right" size={12} /></span>
            </Link></li>
          ))}</ul> : <Empty title={t.redesign.noMeeting} />}
          <Link className="lnk-quiet" to={view === "host" ? "/flags" : "/tasks"}>{t.redesign.openTasks} →</Link>
        </section>
      </div>

      <section aria-labelledby="pinned-projects-title">
        <div className="home-section-head">
          <h2 id="pinned-projects-title">{t.redesign.pinned}</h2>
          <Link to="/projects">{t.projects.openLink}</Link>
        </div>
        {projects.isLoading || meetings.isLoading ? <Spinner label={t.common.loading} />
          : projects.isError ? <ErrorBox error={projects.error} onRetry={() => projects.refetch()} />
          : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
          : !projs.length ? <Empty title={t.projects.none}>{t.projects.noneSub}</Empty>
          : <div className="home-project-layout">
            <div className="home-project-list">
              {projs.map((p, i) => {
                const projectRows = projectMeetings(p.project_id);
                const latest = projectRows.find((m) => (m.meeting_date ?? "").slice(0, 10) >= today) ?? projectRows.at(-1);
                const status = latest ? statusInfo(latest) : null;
                const initials = p.name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase();
                return <button key={p.project_id} type="button" className={`home-project-row ${selectedProjectId === p.project_id ? "selected" : ""}`}
                  aria-pressed={selectedProjectId === p.project_id} onClick={() => setSelectedProjectId(p.project_id)}>
                  <span className={`project-mark p${i % 5}`}>{initials}</span>
                  <span className="home-project-copy"><b>{p.name}</b><small>{p.my_role === "owner" ? t.nav2.roleOwner : t.nav2.roleMember} · {t.projects.peopleMeetings(p.members.length, p.stats.meetings)}</small></span>
                  {status ? <span className={`project-status ${status[1] === "danger" ? "pink" : ""}`}>{status[0]}</span>
                    : p.stats.flagged > 0 ? <span className="project-status pink">{t.projects.flags(p.stats.flagged)}</span> : null}
                </button>;
              })}
              <div className="home-list-end">{all.filter((m) => !m.project).length} {t.home3.noProject} · <Link to="/meetings">{t.projects.openLink} →</Link></div>
            </div>
            <div className="home-project-detail">
              {selectedProject ? <>
                <div className="project-detail-head">
                  <span className="project-mark p0">{selectedProject.name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase()}</span>
                  <span><h3>{selectedProject.name}</h3><p>{t.projects.peopleMeetings(selectedProject.members.length, selectedProject.stats.meetings)}</p></span>
                </div>
                <div className="project-detail-stats">
                  <div className="project-detail-stat"><b>{selectedProject.stats.meetings}</b><small>{t.redesign.meeting}</small></div>
                  <div className="project-detail-stat"><b>{selectedProject.stats.tasks}</b><small>{t.redesign.tasks}</small></div>
                  <div className="project-detail-stat"><b>{selectedProject.stats.flagged}</b><small>{t.nav2.flags}</small></div>
                </div>
                <div className="project-detail-actions"><Link to={`/projects/${selectedProject.project_id}`}>{t.redesign.openProject} →</Link></div>
              </> : <p className="project-detail-placeholder">{t.redesign.chooseProject}</p>}
            </div>
          </div>}
      </section>
    </div>
  );
}
