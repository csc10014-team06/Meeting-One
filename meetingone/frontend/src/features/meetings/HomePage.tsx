import { useState } from "react";
import { Link } from "react-router-dom";
import { PROCESSING, useMeetings } from "@/api/meetings";
import { useProjects } from "@/api/work";
import { minutesBetween, planPhase, splitMinutes, useNowVN, usePlans } from "@/api/plans";
import type { Meeting, MeetingPlan, Project } from "@/api/types";
import { useUser } from "@/app/AuthProvider";
import { asViewed, useViewAs } from "@/app/viewAs";
import { fmtDate, fmtLongDate, todayIso } from "@/lib/time";
import { Badge, Empty, ErrorBox, Icon, Spinner } from "@/ui";
import { initials } from "@/ui/Avatar";
import { t } from "@/i18n";
import { meetingLink, statusInfo } from "./common";
import { type CalMeeting, MeetingCalendar } from "./MeetingCalendar";

const meetingName = (m: Meeting) => m.title || m.audio?.file_name || m.meeting_id;
const newestFirst = (a: Meeting, b: Meeting) => (b.meeting_date ?? "").localeCompare(a.meeting_date ?? "") || b.created_at.localeCompare(a.created_at);
/** Projects with the most recent meeting first; projects without meetings last, by name. */
export const byRecent = (a: Project, b: Project) =>
  (b.stats.last_meeting_date ?? "").localeCompare(a.stats.last_meeting_date ?? "") || a.name.localeCompare(b.name);

/** Figma project colours, in order: blue, teal, pink, purple, yellow (avatar tint + sub-line ink + sidebar dot).
 *  Chosen from the project id, so a project keeps its colour on every page, archived or not. */
export const PROJECT_TONES = ["blue", "teal", "pink", "purple", "yellow"] as const;
export const projectTone = (projectId: number) => PROJECT_TONES[(((projectId - 1) % PROJECT_TONES.length) + PROJECT_TONES.length) % PROJECT_TONES.length];

const needsNames = (m: Meeting) => m.my_role === "host" && m.status === "awaiting_speakers";
const needsReview = (m: Meeting) => m.my_role === "host" && m.status === "done" && m.review_state === "in_review";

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

/** Figma "C7 - Project Row": tinted initials circle, the name in the display face, "role · people · meetings" in the
 *  project colour, and one chip for what the project needs from me. The arrow opens its meetings in place; the
 *  name opens the project page. */
export function ProjectRow({ project, meetings, open, onToggle, tone }: {
  project: Project; meetings: Meeting[]; open: boolean; onToggle: () => void; tone: string;
}) {
  const name = project.name;
  const id = `hp-p-${project.project_id}`;
  const more = project.stats.meetings - meetings.length;
  const chip = meetings.some(needsReview) ? t.fig.needReview : meetings.some(needsNames) ? t.fig.needNames : null;
  return (
    <div className={`hp-proj tone-${tone} ${open ? "open" : ""}`}>
      <div className="hp-proj-row">
        <span className="hp-av" aria-hidden="true">{initials(name)}</span>
        <Link className="hp-proj-main" to={`/projects/${project.project_id}`}>
          <b>{name}</b>
          <small>
            {project.my_role === "owner" ? t.fig.roleOwner : t.fig.roleMember} · {t.fig.people(project.members.length)} · {t.fig.meetingsN(project.stats.meetings)}
          </small>
        </Link>
        {chip && <span className="pill p-warning">{chip}</span>}
        {project.stats.flagged > 0 && <span className="pill p-danger">{t.projects.flags(project.stats.flagged)}</span>}
        <button type="button" className="hp-toggle" aria-expanded={open} aria-controls={id}
                aria-label={open ? t.home3.hideMeetings(name) : t.home3.showMeetings(name)} onClick={onToggle}>
          <Icon name={open ? "chevron-up" : "chevron-down"} size={18} />
        </button>
      </div>
      {open && (
        <div id={id} className="hp-proj-meetings">
          {meetings.length ? <ul>{meetings.map((m) => <MeetingLine key={m.meeting_id} m={m} />)}</ul>
            : <p className="hint">{t.home3.noProjectMeetings}</p>}
          {more > 0 && <Link className="lnk-quiet" to={`/projects/${project.project_id}?tab=meetings`}>{t.home3.seeAll(project.stats.meetings)}</Link>}
        </div>
      )}
    </div>
  );
}

/** Figma "Cuộc họp tiếp theo": the gradient-bordered card. Scheduling has no screens yet, so it features the meeting
 *  that needs me first (names, then review), else my newest meeting. */
function FeaturedMeeting({ m, needs }: { m: Meeting; needs: boolean }) {
  const project = m.project?.name ?? t.fig.noProjectShort;
  const action = needsNames(m) ? t.fig.nameSpeakers : needsReview(m) ? t.fig.reviewTasks : t.fig.openMeeting;
  const mins = m.audio?.duration_ms ? Math.round(m.audio.duration_ms / 60000) : null;
  const people = m.participants.length + (m.guests?.length ?? 0);
  return (
    <section className="next-card" aria-labelledby="next-title">
      <div className="next-inner">
        <div className="next-main">
          <span className="next-eyebrow"><i className="sdot d-info" aria-hidden="true" />{needs ? t.fig.eyebrowNeeds : t.fig.eyebrowLatest} · {project}</span>
          <h2 id="next-title">{meetingName(m)}</h2>
          <p>
            {fmtLongDate(m.meeting_date)}{people ? ` · ${t.fig.people(people)}` : ""} · {m.my_role === "host" ? t.common.host : t.common.member}
          </p>
          <div className="next-actions">
            <Link className="btn btn-dark" to={meetingLink(m)}>{action}</Link>
            {action !== t.fig.openMeeting && <Link className="btn btn-soft" to={`/meetings/${m.meeting_id}`}>{t.fig.openMeeting}</Link>}
          </div>
        </div>
        {mins !== null && (
          <div className="next-count">
            <span className="n">{mins}<small> {t.fig.minUnit}</small></span>
            <span className="l">{t.fig.minRecorded}</span>
          </div>
        )}
      </div>
    </section>
  );
}

/** Figma "N việc đang chờ bạn": the big count, one row per meeting that needs me (pink = names, blue = review,
 *  teal = still processing), "See all". */
function WaitingCard({ items }: { items: Meeting[] }) {
  const shown = items.slice(0, 3);
  return (
    <section className="card wait-card" aria-labelledby="wait-h">
      <div className="wait-head">
        <span className="wait-n">{items.length}</span>
        <h2 id="wait-h">{t.fig.waiting}</h2>
      </div>
      {shown.length ? (
        <ul>
          {shown.map((m) => {
            const [tone, text] = needsNames(m) ? ["danger", t.fig.nameSpeakersOf(meetingName(m))]
              : needsReview(m) ? ["info", t.fig.reviewOf(meetingName(m))] : ["success", t.fig.processingOf(meetingName(m))];
            const [verb, ...rest] = text.split(" · ");
            return (
              <li key={m.meeting_id}>
                <Link to={meetingLink(m)}>
                  <i className={`sdot d-${tone}`} aria-hidden="true" />
                  <span className="wt"><b>{verb}</b> · {rest.join(" · ")}</span>
                  <Icon name="chevron-right" size={18} />
                </Link>
              </li>
            );
          })}
        </ul>
      ) : <p className="hint">{t.fig.noWaiting}</p>}
      <Link className="see-all" to="/meetings">{t.fig.allMeetings} <Icon name="arrow-right" size={14} /></Link>
    </section>
  );
}

/** Figma "Cuộc họp tiếp theo" for a planned meeting: eyebrow with the project, title, "when · Meet · people · role",
 *  Join Google Meet + Agenda, and the countdown (or "live"). */
function NextPlan({ p, now }: { p: MeetingPlan; now: string }) {
  const phase = planPhase(p, now);
  const mins = Math.max(0, minutesBetween(now, p.starts_at));
  const left = splitMinutes(mins);
  const today = p.starts_at.slice(0, 10) === now.slice(0, 10);
  const people = new Set([...p.attendees.map((a) => a.user_id), p.organizer?.user_id]).size;
  return (
    <section className="next-card" aria-labelledby="next-title">
      <div className="next-inner">
        <div className="next-main">
          <span className="next-eyebrow"><i className="sdot d-info" aria-hidden="true" />{t.fig.eyebrowNext} · {p.project?.name ?? t.plans.noProject}</span>
          <h2 id="next-title">{p.title}</h2>
          <p>
            {today ? t.plans.today : fmtLongDate(p.starts_at)} {p.starts_at.slice(11, 16)}–{p.ends_at.slice(11, 16)}
            {p.meet_url ? " · Google Meet" : ""} · {t.plans.people(people)} · {p.my_role === "organizer" ? t.plans.youHost : t.plans.hosts(p.organizer?.display_name ?? "?")}
          </p>
          <div className="next-actions">
            {p.meet_url && <a className="btn btn-dark" href={p.meet_url} target="_blank" rel="noopener noreferrer">{t.plans.joinMeet} <Icon name="external" size={16} /></a>}
            <Link className={`btn ${p.meet_url ? "btn-soft" : "btn-dark"}`} to={`/plans/${p.plan_id}`}>{t.plans.agendaTitle}</Link>
          </div>
        </div>
        <div className="next-count">
          {phase === "live" ? <span className="pill p-info">{t.plans.live}</span> : mins < 1440 ? (
            <>
              <span className="n">{mins < 60 ? mins : left.h}<small> {mins < 60 ? t.fig.minUnit : `${t.fig.hourUnit}${left.m ? ` ${left.m} ${t.fig.minUnit}` : ""}`}</small></span>
              <span className="l">{t.fig.untilStart}</span>
            </>
          ) : null}
        </div>
      </div>
    </section>
  );
}

const MAX_PROJECTS = 8;

/** 01 · Home (Figma v3 "S2 - Default"): greeting, the featured meeting and what is waiting for me, then my projects
 *  (each opens its meetings in place) next to the month calendar of meetings, and the meetings in no project. */
export function HomePage() {
  const me = useUser();
  const view = useViewAs();
  const meetings = useMeetings(100);
  const projects = useProjects(false);
  const [open, setOpen] = useState<Set<number | "none">>(new Set());
  const toggle = (k: number | "none") => setOpen((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });

  // "view as member" (demo): my hosted meetings read as a member's, so no host actions or "needs you" chips
  const all = (meetings.data?.items ?? []).map((m) => asViewed(m, view));
  const needsMe = view === "host" ? all.filter((m) => needsNames(m) || needsReview(m)).sort(newestFirst) : [];
  const processing = all.filter((m) => PROCESSING.includes(m.status)).sort(newestFirst);
  const waiting = [...needsMe, ...processing];
  const featured = needsMe[0] ?? [...all].sort(newestFirst)[0];
  const now = useNowVN();
  const plans = usePlans({ from: now.slice(0, 10) });
  // the next planned meeting (live or ahead) takes the featured card; else the meeting that needs me
  const nextPlan = (plans.data?.items ?? []).find((p) => ["live", "upcoming"].includes(planPhase(p, now)));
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
          <h1 className="page-title">{t.fig.greet(new Date().getHours(), me.display_name)}</h1>
          <p>{t.fig.homeSub(fmtLongDate(todayIso()), waiting.length)}</p>
        </div>
      </header>

      {meetings.isLoading ? <Spinner label={t.common.loading} />
        : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
        : (
          <div className="home-top" role="region" aria-label={t.home.myMeetings}>
            {nextPlan ? <NextPlan p={nextPlan} now={now} />
              : featured ? <FeaturedMeeting m={featured} needs={!!needsMe[0]} />
              : <section className="card next-empty"><Empty title={t.home.noMeetings}>{t.fig.noMeetingsYet}</Empty></section>}
            <WaitingCard items={waiting} />
          </div>
        )}

      <div className="home-grid">
        <section className="home-main" aria-labelledby="hp">
          <div className="sec-head">
            <h2 id="hp" className="sec-label">{t.fig.projectsSec}</h2>
            <Link className="link-btn" to="/projects">{t.fig.allProjects}</Link>
          </div>
          {projects.isLoading || meetings.isLoading ? <Spinner label={t.common.loading} />
            : projects.isError ? <ErrorBox error={projects.error} onRetry={() => projects.refetch()} />
            : !projs.length && !loose.length ? <Empty title={t.home2.noProjects}>{t.home2.noProjectsSub}</Empty>
            : (
              <div className="hp-projects">
                {projs.map((p) => (
                  <ProjectRow key={p.project_id} project={p} meetings={inProject(p.project_id)} tone={projectTone(p.project_id)}
                              open={open.has(p.project_id)} onToggle={() => toggle(p.project_id)} />
                ))}
              </div>
            )}
          {loose.length > 0 && (
            <div className="hp-loose">
              <p>
                {t.fig.loose(loose.length)}
                <button type="button" className="link-btn" aria-expanded={open.has("none")} aria-controls="hp-p-none"
                        aria-label={open.has("none") ? t.home3.hideMeetings(t.home3.noProject) : t.home3.showMeetings(t.home3.noProject)}
                        onClick={() => toggle("none")}>
                  {open.has("none") ? t.fig.hide : t.fig.see}
                </button>
              </p>
              {open.has("none") && <ul id="hp-p-none" className="card hp-loose-list">{loose.map((m) => <MeetingLine key={m.meeting_id} m={m} />)}</ul>}
            </div>
          )}
        </section>
        <MeetingCalendar items={cal} />
      </div>
    </>
  );
}
