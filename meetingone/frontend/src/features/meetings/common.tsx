import { Link, NavLink } from "react-router-dom";
import { PROCESSING } from "@/api/meetings";
import { useProjects } from "@/api/work";
import type { Meeting } from "@/api/types";
import { fmtLongDate, fmtMinutes } from "@/lib/time";
import { Avatar, Badge, Icon, type Tone } from "@/ui";
import { t } from "@/i18n";
import { MeetingPeople } from "./MeetingPeople";

/** Where a click on a meeting goes, by status and role (prototype meetingLink). */
export function meetingLink(m: Pick<Meeting, "meeting_id" | "status" | "review_state" | "my_role">): string {
  const base = `/meetings/${m.meeting_id}`;
  if (m.status === "awaiting_speakers") return m.my_role === "host" ? `${base}/speakers` : `${base}/processing`;
  if (m.status === "done") return m.review_state === "in_review" && m.my_role === "host" ? `${base}/review` : base;
  return `${base}/processing`;
}

export function statusInfo(m: Pick<Meeting, "status" | "review_state">): [string, Tone] {
  if (m.status === "failed") return [t.status.failed, "danger"];
  if (m.status === "awaiting_speakers") return [t.status.awaiting_speakers, "warning"];
  if (m.status === "done") return m.review_state === "confirmed" ? [t.status.confirmed, "success"] : [t.status.in_review, "info"];
  return [t.status[m.status] ?? m.status, "info"];
}

export function StatusPill({ m }: { m: Pick<Meeting, "status" | "review_state"> }) {
  const [label, tone] = statusInfo(m);
  return <Badge tone={tone}>{label}</Badge>;
}

export const isProcessing = (status: string) => PROCESSING.includes(status);

/** Meeting header (v2): breadcrumb, title, "date · host · length · status", project and guests (D16), participants on the right.
 *  With `heading` it is a step page (processing, speakers, review): the page name is the title, the meeting name
 *  moves into the breadcrumb, and `lead` explains the step. */
export function MeetingHead({ m, right, heading, lead, crumb }: {
  m: Meeting; right?: React.ReactNode; heading?: React.ReactNode; lead?: React.ReactNode; crumb?: React.ReactNode;
}) {
  const name = m.title || m.audio?.file_name || m.meeting_id;
  const host = m.host?.display_name ?? m.participants.find((p) => p.role === "host")?.display_name;
  return (
    <>
    <header className="m-head">
      <div className="m-head-main">
        <div className="crumbs"><Link to="/">{t.nav.home}</Link> / {crumb ?? (heading ? name : t.meeting.crumb)}</div>
        {heading ? <h1 className="page-title">{heading}</h1> : <h1>{name}</h1>}
        {heading ? lead && <p className="lead">{lead}</p> : (
          <div className="m-meta">
            <span>{fmtLongDate(m.meeting_date)}</span>
            {host && <><span>·</span><span>{t.meeting.host(host)}</span></>}
            {!!m.audio?.duration_ms && <><span>·</span><span>{fmtMinutes(m.audio.duration_ms)}</span></>}
            <StatusPill m={m} />
            {m.is_demo && <span className="demo-label">{t.common.demoLabel}</span>}
          </div>
        )}
        <MeetingPeople m={m} />
      </div>
      <div className="m-head-side">
        {/* v3: step pages (review, speakers) keep the right side for their actions; the avatar stack is on the details page */}
        {!heading && (
          <span className="stack" aria-label={t.meeting.participants(m.participants.length)} title={m.participants.map((p) => p.display_name).join(", ")}>
            {m.participants.slice(0, 4).map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} src={p.avatar_url} size={30} />)}
            {m.participants.length > 4 && <span className="avatar av-none" style={{ width: 30, height: 30 }}>+{m.participants.length - 4}</span>}
          </span>
        )}
        {heading && <StatusPill m={m} />}
        {right}
      </div>
    </header>
    {m.simulated && (
      <div className="banner warn sim-banner" role="note">
        <Icon name="warn" size={16} /> {m.is_demo ? t.meeting.simDemo : t.meeting.simFake}
      </div>
    )}
    </>
  );
}

/** Sidebar: my active projects (v3 "pinned projects": a coloured dot per project). The list scrolls inside the
 *  fixed left column. */
const DOTS = ["info", "success", "warning", "danger", "neutral"];
export function SidebarProjects() {
  const q = useProjects(false);
  const items = q.data?.items ?? [];
  if (!items.length) return null;
  return (
    <div className="recent">
      <div className="section-label">{t.nav2.projectsLabel}</div>
      {items.map((p, i) => (
        <NavLink key={p.project_id} to={`/projects/${p.project_id}`} title={p.name}>
          <i className={`sdot d-${DOTS[i % DOTS.length]}`} aria-hidden="true" />{p.name}
        </NavLink>
      ))}
    </div>
  );
}
