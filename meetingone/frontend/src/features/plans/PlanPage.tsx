import { useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { ApiError } from "@/api/client";
import { useMeeting } from "@/api/meetings";
import { canEditPlan, minutesBetween, nowVN, planPhase, useCancelPlan, useCreateMeetLink, usePlan, type PlanPhase } from "@/api/plans";
import type { MeetingPlan } from "@/api/types";
import { errorText } from "@/api/errorText";
import { fmtLongDate } from "@/lib/time";
import { Avatar, Button, ErrorBox, Icon, Modal, Spinner, useToast } from "@/ui";
import { meetingLink, statusInfo } from "@/features/meetings/common";
import { t } from "@/i18n";

const hm = (x: string) => x.slice(11, 16);
const PHASE: Record<PlanPhase, [string, string]> = {
  upcoming: [t.plans.upcomingBadge, "p-neutral"], live: [t.plans.live, "p-info"], ended: [t.plans.ended, "p-neutral"], cancelled: [t.plans.cancelled, "p-danger"],
};

/** The Google Meet card (gradient border while the meeting is ahead or live): link, copy, join; or why there is no
 *  link, with "Create Meet link" for the organizer before the start. */
function MeetCard({ p, phase, now }: { p: MeetingPlan; phase: PlanPhase; now: string }) {
  const toast = useToast();
  const make = useCreateMeetLink(p.plan_id);
  const lead = phase === "live" ? t.plans.liveNote : t.plans.startsIn(Math.max(1, minutesBetween(now, p.starts_at)));
  const copy = () => navigator.clipboard?.writeText(p.meet_url ?? "").then(() => toast(t.plans.copied), () => toast(t.common.networkError));
  return (
    <section className="next-card meet-card" aria-label="Google Meet">
      <div className="next-inner meet-inner">
        <div className="meet-head">
          <span className="meet-ic" aria-hidden="true"><Icon name="video" size={18} /></span>
          <span><b>Google Meet</b><small>{lead}</small></span>
        </div>
        {p.meet_url ? (
          <>
            <div className="meet-link">
              <span>{p.meet_url.replace(/^https:\/\//, "")}</span>
              <button type="button" className="link-btn" onClick={copy}><Icon name="copy" size={14} /> {t.plans.copy}</button>
            </div>
            <a className="btn btn-dark" href={p.meet_url} target="_blank" rel="noopener noreferrer">{t.plans.joinMeet} <Icon name="external" size={16} /></a>
          </>
        ) : (
          <div className={`meet-none ${p.meet_state === "failed" ? "bad" : ""}`}>
            <p>{p.meet_state === "failed" ? t.plans.meetFailed : p.my_role === "organizer" ? t.plans.meetNone : t.plans.meetNoneMember}</p>
            {p.my_role === "organizer" && phase === "upcoming" && (
              <Button variant="outline" size="sm" busy={make.isPending}
                      onClick={() => make.mutate(undefined, { onError: (e) => toast(e instanceof ApiError && e.status === 503 ? t.plans.meetFailed : errorText(e)) })}>
                <Icon name="video" size={14} /> {t.plans.createMeet}
              </Button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

/** "Ended with recording": the linked meeting, its status and the way to it. */
function RecordingCard({ meetingId }: { meetingId: string }) {
  const m = useMeeting(meetingId);
  if (!m.data) return m.isError ? null : <section className="card rec-card"><Spinner label={t.common.loading} /></section>;
  const [label, tone] = statusInfo(m.data);
  const mins = m.data.audio?.duration_ms ? Math.round(m.data.audio.duration_ms / 60000) : null;
  return (
    <section className="card rec-card">
      <span className="rec-ic" aria-hidden="true"><Icon name="file" size={18} /></span>
      <span className="rec-t">
        <b>{t.plans.recTitle}{mins ? ` · ${t.v3.minutes(mins)}` : ""} <span className={`pill p-${tone === "warning" ? "warning" : tone}`}>{label}</span></b>
        <small>{t.plans.recLinked}</small>
      </span>
      <Link className="btn btn-dark" to={meetingLink(m.data)}>{t.plans.openRecording}</Link>
    </section>
  );
}

/** 02 · Plan detail (Figma "Plan Detail / Host", "/ Member", "/ Live", "/ Ended …", "/ Cancelled", "/ Cancel Dialog"):
 *  header with the phase, the Meet card or the recording, the agenda, and the attendees. The organizer edits or
 *  cancels before the start. */
export function PlanPage() {
  const { id = "0" } = useParams();
  const q = usePlan(Number(id));
  const toast = useToast();
  const cancel = useCancelPlan(Number(id));
  const [asking, setAsking] = useState(false);
  const [now] = useState(() => nowVN());
  if (q.isError) return q.error instanceof ApiError && q.error.status === 404 ? <Navigate to="/plans" replace /> : <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Spinner label={t.common.loading} />;
  const p = q.data;
  const phase = planPhase(p, now);
  const [badge, badgeTone] = PHASE[phase];
  const editable = canEditPlan(p, now);
  const others = p.attendees.filter((a) => a.user_id !== p.organizer?.user_id);
  const agenda = (p.agenda ?? "").split("\n").map((x) => x.trim()).filter(Boolean);
  const host = p.my_role === "organizer" ? t.plans.youHost : t.plans.hosts(p.organizer?.display_name ?? "?");
  return (
    <>
      <header className="page-head">
        <div>
          <div className="crumbs">
            <Link to="/plans">{t.plans.calendar}</Link><Icon name="chevron-right" size={14} />
            {p.project ? <Link to={`/projects/${p.project.project_id}`}>{p.project.name}</Link> : t.plans.noProject}
          </div>
          <div className="pd-title-row">
            <h1 className="page-title">{p.title}</h1>
            <span className={`pill ${badgeTone}`}>{badge}</span>
          </div>
          <p>{fmtLongDate(p.starts_at)} · {hm(p.starts_at)}–{hm(p.ends_at)} · {host}</p>
        </div>
        {editable && (
          <div className="pd-actions">
            <Link className="btn btn-outline" to={`/plans/${p.plan_id}/edit`}><Icon name="edit" size={16} /> {t.plans.edit}</Link>
            <Button variant="soft" className="danger-text" onClick={() => setAsking(true)}><Icon name="x" size={16} /> {t.plans.cancel}</Button>
          </div>
        )}
      </header>
      <div className="pd-grid">
        <div className="col-stack">
          {phase === "cancelled" && <div className="banner warn" role="status"><Icon name="warn" size={16} /> {t.plans.cancelledNote}</div>}
          {(phase === "upcoming" || phase === "live") && <MeetCard p={p} phase={phase} now={now} />}
          {phase === "ended" && (p.meeting_id ? <RecordingCard meetingId={p.meeting_id} /> : (
            <section className="card rec-card">
              <span className="rec-ic" aria-hidden="true"><Icon name="file" size={18} /></span>
              <span className="rec-t"><b>{t.plans.recNone}</b><small>{t.plans.recNoneHint}</small></span>
              {(p.my_role === "organizer" || p.my_role === "attendee") && (
                <Link className="btn btn-dark" to={`/meetings/new?plan=${p.plan_id}`}><Icon name="upload-arrow" size={16} /> {t.plans.uploadRec}</Link>
              )}
            </section>
          ))}
          <section className="card pd-card" aria-labelledby="pl-agenda">
            <h2 id="pl-agenda" className="sec-label">{t.plans.agendaTitle}</h2>
            {agenda.length ? <ol className="agenda">{agenda.map((x, i) => <li key={i}>{x}</li>)}</ol> : <p className="hint">{t.plans.noAgenda}</p>}
          </section>
        </div>
        <section className="card pd-card" aria-labelledby="pl-people">
          <h2 id="pl-people" className="sec-label">{t.plans.attendeesN(others.length + 1)}</h2>
          <ul className="pd-members">
            {p.organizer && (
              <li>
                <Avatar name={p.organizer.display_name} id={p.organizer.user_id} src={p.organizer.avatar_url} size={32} />
                <b>{p.organizer.display_name} <span className="pill p-info">{t.plans.organizer}</span></b>
              </li>
            )}
            {others.map((a) => (
              <li key={a.user_id}><Avatar name={a.display_name} id={a.user_id} src={a.avatar_url} size={32} /><b>{a.display_name}</b></li>
            ))}
          </ul>
        </section>
      </div>
      <Modal open={asking} onOpenChange={setAsking} title={t.plans.cancelTitle(p.title)}
             description={t.plans.cancelText(others.map((a) => a.display_name).join(", "))}
             footer={<>
               <Button variant="soft" onClick={() => setAsking(false)}>{t.plans.keep}</Button>
               <Button variant="danger" busy={cancel.isPending}
                       onClick={() => cancel.mutate(undefined, { onSuccess: () => { setAsking(false); toast(t.plans.cancelledToast); }, onError: (e) => toast(errorText(e)) })}>
                 {t.plans.cancel}
               </Button>
             </>}>
        <span className="prow-avs">{others.map((a) => <Avatar key={a.user_id} name={a.display_name} id={a.user_id} src={a.avatar_url} size={28} />)}</span>
      </Modal>
    </>
  );
}
