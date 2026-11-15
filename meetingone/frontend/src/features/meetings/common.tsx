import { Link, NavLink } from "react-router-dom";
import { PROCESSING, useMeetings } from "@/api/meetings";
import type { Meeting } from "@/api/types";
import { fmtDate } from "@/lib/time";
import { Avatar, Pill, type Tone } from "@/ui";
import { t } from "@/strings.vi";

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
  return <Pill tone={tone} className="status-pill">{label}</Pill>;
}

export const isProcessing = (status: string) => PROCESSING.includes(status);

export function MeetingHead({ m, right }: { m: Meeting; right?: React.ReactNode }) {
  return (
    <div className="m-head">
      <div>
        <div className="crumbs"><Link to="/">{t.nav.home}</Link> / {m.title || m.meeting_id}</div>
        <h1>{m.title || m.audio?.file_name || m.meeting_id}</h1>
        <div className="m-meta">
          <StatusPill m={m} />
          {m.is_demo && <span className="demo-label">{t.common.demoLabel}</span>}
          <span>{fmtDate(m.meeting_date)}</span>
          <span>·</span>
          <span>{t.meeting.participants(m.participants.length)}</span>
          <span className="stack">
            {m.participants.slice(0, 6).map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} />)}
          </span>
        </div>
      </div>
      {right}
    </div>
  );
}

/** Sidebar: recent meetings. */
export function RecentMeetings() {
  const q = useMeetings(6);
  const items = q.data?.items ?? [];
  if (!items.length) return null;
  return (
    <div className="recent">
      <div className="section-label">{t.nav.meetings}</div>
      {items.map((m) => (
        <NavLink key={m.meeting_id} to={meetingLink(m)} title={m.title ?? m.meeting_id}>
          {m.title || m.audio?.file_name || m.meeting_id}
        </NavLink>
      ))}
    </div>
  );
}
