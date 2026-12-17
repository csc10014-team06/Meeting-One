import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { minutesBetween, nowVN, planPhase, usePlans } from "@/api/plans";
import type { MeetingPlan } from "@/api/types";
import { useProjects } from "@/api/work";
import { fmtLongDate } from "@/lib/time";
import { Empty, ErrorBox, Icon, Select, Spinner } from "@/ui";
import { projectTone } from "@/features/meetings/HomePage";
import { t } from "@/i18n";

const dayOf = (p: MeetingPlan) => p.starts_at.slice(0, 10);
const hm = (x: string) => x.slice(11, 16);

/** "Hôm nay · Thứ Sáu, 11/12/2026" for today, else the long date. */
function dayLabel(day: string, today: string) {
  return day === today ? `${t.plans.today} · ${fmtLongDate(day)}` : fmtLongDate(day);
}

/** The Join button: dark for the meeting that is live or next, outlined for the others; a quiet pill when the plan
 *  has no link yet. Opens Google Meet in a new tab. */
function MeetButton({ p, strong }: { p: MeetingPlan; strong: boolean }) {
  if (!p.meet_url) return <span className="pill p-neutral">{t.plans.meetLater}</span>;
  return (
    <a className={`btn ${strong ? "btn-dark" : "btn-outline"} btn-sm`} href={p.meet_url} target="_blank" rel="noopener noreferrer">
      {t.plans.joinMeet} <Icon name="external" size={14} />
    </a>
  );
}

/** Figma "Calendar / Upcoming" row: time (today) or date tile, title + "time · Meet · people", project chip, host,
 *  live badge, and the Join / Upload / Open action on the right. The title opens the plan. */
export function PlanRow({ p, i, today, now, strong, projectIndex }: {
  p: MeetingPlan; i: number; today: string; now: string; strong?: boolean; projectIndex: (id: number) => number;
}) {
  const phase = planPhase(p, now);
  const tone = p.project ? projectTone(projectIndex(p.project.project_id)) : "neutral";
  const left = phase === "live" ? minutesBetween(now, p.ends_at) : 0;
  const host = p.my_role === "organizer" ? t.plans.youHost : t.plans.hosts(p.organizer?.display_name ?? "?");
  const sub = [
    phase === "live" ? `${hm(p.starts_at)}–${hm(p.ends_at)} · ${t.plans.leftMin(left)}` : `${hm(p.starts_at)}–${hm(p.ends_at)}`,
    p.meet_url ? "Google Meet" : null,
    t.plans.people(new Set([...p.attendees.map((a) => a.user_id), p.organizer?.user_id]).size),
  ].filter(Boolean).join(" · ");
  const canUpload = (p.my_role === "organizer" || p.my_role === "attendee") && phase === "ended" && !p.meeting_id;
  return (
    <div className={`plan-row ${phase === "live" ? "live" : ""} ${phase === "cancelled" ? "cancelled" : ""} tone-${tone}`} data-i={i}>
      {dayOf(p) === today && phase !== "cancelled"
        ? <span className="dt time">{hm(p.starts_at)}</span>
        : <span className="dt"><small>{t.fig.monthShort(Number(p.starts_at.slice(5, 7)))}</small><b>{p.starts_at.slice(8, 10)}</b></span>}
      <Link className="plan-t" to={`/plans/${p.plan_id}`}>
        <b>{p.title}</b>
        <small>{sub}</small>
      </Link>
      <span className="plan-proj">
        {p.project ? <span className="pill proj-chip"><i className="sdot" aria-hidden="true" />{p.project.name}</span>
          : <span className="pill p-neutral">{t.plans.noProject}</span>}
      </span>
      <span className="plan-host">{host}</span>
      <span className="plan-state">
        {phase === "live" && <span className="pill p-info"><i className="sdot d-info" aria-hidden="true" /> {t.plans.live}</span>}
        {phase === "cancelled" && <span className="pill p-danger">{t.plans.cancelled}</span>}
        {phase === "ended" && <span className={`pill ${p.meeting_id ? "p-success" : "p-neutral"}`}>{p.meeting_id ? t.plans.hasRecording : t.plans.noRecording}</span>}
      </span>
      <span className="plan-act">
        {(phase === "upcoming" || phase === "live") && <MeetButton p={p} strong={!!strong || phase === "live"} />}
        {phase === "ended" && p.meeting_id && <Link className="btn btn-outline btn-sm" to={`/meetings/${p.meeting_id}`}>{t.plans.openRecording}</Link>}
        {canUpload && <Link className="btn btn-dark btn-sm" to={`/meetings/new?plan=${p.plan_id}`}><Icon name="upload-arrow" size={14} /> {t.plans.uploadRec}</Link>}
      </span>
    </div>
  );
}

/** Groups plans by day, keeping the order they come in. */
function byDay(items: MeetingPlan[]): [string, MeetingPlan[]][] {
  const out: [string, MeetingPlan[]][] = [];
  for (const p of items) {
    const last = out[out.length - 1];
    if (last && last[0] === dayOf(p)) last[1].push(p);
    else out.push([dayOf(p), [p]]);
  }
  return out;
}

const PAST_DAYS = 180;
const shiftDays = (day: string, by: number) => {
  const d = new Date(Date.UTC(+day.slice(0, 4), +day.slice(5, 7) - 1, +day.slice(8, 10) + by));
  return d.toISOString().slice(0, 10);
};

/** 02 · Meetings calendar (Figma "Calendar / Upcoming" and "Calendar / Past"): plans I host, attend or that belong to
 *  my projects, grouped by day; Upcoming includes the live one; Past (last 180 days) shows recordings and cancelled. */
export function PlansPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "past" ? "past" : "upcoming";
  const project = params.get("project") ?? "";
  const [now] = useState(() => nowVN());
  const today = now.slice(0, 10);
  const projects = useProjects(false);
  const pid = project ? Number(project) : undefined;
  const up = usePlans({ from: today, project_id: pid });
  const past = usePlans({ from: shiftDays(today, -PAST_DAYS), to: today, project_id: pid, include_cancelled: true });
  const upItems = (up.data?.items ?? []).filter((p) => ["upcoming", "live"].includes(planPhase(p, now)));
  const pastItems = (past.data?.items ?? []).filter((p) => ["ended", "cancelled"].includes(planPhase(p, now))).reverse();
  const q = tab === "past" ? past : up;
  const items = tab === "past" ? pastItems : upItems;
  const all = projects.data?.items ?? [];
  const projectIndex = (id: number) => Math.max(0, all.findIndex((x) => x.project_id === id));
  const go = (next: Record<string, string>) => setParams(Object.fromEntries(Object.entries({ tab, project, ...next }).filter(([k, v]) => v && !(k === "tab" && v === "upcoming"))), { replace: true });
  const firstStrong = upItems[0]?.plan_id;
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.plans.calendar}</h1>
          <p>{t.plans.calendarSub}</p>
        </div>
        <Link className="btn btn-outline" to={project ? `/plans/new?project=${project}` : "/plans/new"}><Icon name="plus" size={18} /> {t.plans.schedule}</Link>
      </header>
      <div className="plans-bar">
        <div className="segmented" role="group" aria-label={t.plans.calendar}>
          <button type="button" aria-pressed={tab === "upcoming"} onClick={() => go({ tab: "upcoming" })}>{t.plans.upcoming} <span className="n">{upItems.length}</span></button>
          <button type="button" aria-pressed={tab === "past"} onClick={() => go({ tab: "past" })}>{t.plans.past} <span className="n">{pastItems.length}</span></button>
        </div>
        <Select className="plans-filter" aria-label={t.plans.filterProject} value={project} onChange={(v) => go({ project: v })}
                emptyLabel={t.plans.allProjects} options={all.map((p) => ({ value: String(p.project_id), label: p.name }))} />
        <Link className="link-btn" to="/meetings">{t.fig.allMeetings}</Link>
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} />
        : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : !items.length ? (
          <section className="card empty">
            {project ? <Empty title={t.plans.noMatch}><button type="button" className="link-btn" onClick={() => go({ project: "" })}>{t.plans.showAll}</button></Empty>
              : tab === "past" ? <Empty title={t.plans.noPast}>{t.plans.noPastSub}</Empty>
              : <Empty title={t.plans.noUpcoming}>{t.plans.noUpcomingSub}</Empty>}
            {tab === "upcoming" && !project && <Link className="btn btn-dark" to="/plans/new"><Icon name="plus" size={18} /> {t.plans.schedule}</Link>}
          </section>
        ) : (
          <div className="plan-days">
            {byDay(items).map(([day, list]) => (
              <section key={day} aria-label={dayLabel(day, today)}>
                <h2 className="plan-day">{dayLabel(day, today)}</h2>
                <div className="plan-list">
                  {list.map((p, i) => <PlanRow key={p.plan_id} p={p} i={i} today={today} now={now} strong={p.plan_id === firstStrong} projectIndex={projectIndex} />)}
                </div>
              </section>
            ))}
          </div>
        )}
    </>
  );
}
