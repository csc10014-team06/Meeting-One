import { useState } from "react";
import { Link } from "react-router-dom";
import { useMeetings } from "@/api/meetings";
import { useMyTasks } from "@/api/tasks";
import { useUser } from "@/app/AuthProvider";
import { daysUntil, fmtDate } from "@/lib/time";
import { DuePill, Empty, ErrorBox, Icon, Spinner } from "@/ui";
import { t } from "@/strings.vi";
import { StatusPill, meetingLink } from "./common";

/** 02 · Home (v1): my meetings, tasks due soon. */
export function HomePage() {
  const me = useUser();
  const meetings = useMeetings(50);
  const tasks = useMyTasks();
  const [q, setQ] = useState("");
  const items = (meetings.data?.items ?? []).filter((m) => !q || (m.title ?? m.audio?.file_name ?? "").toLowerCase().includes(q.toLowerCase()));
  const open = (tasks.data ?? []).filter((x) => x.work_status !== "done");
  const soon = open.filter((x) => x.deadline && daysUntil(x.deadline) <= 7).slice(0, 5);
  const toReview = (meetings.data?.items ?? []).filter((m) => m.my_role === "host" && (m.status === "awaiting_speakers" || m.review_state === "in_review"));

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">{t.home.hello(me.display_name)}</h1>
          <p>{t.home.sub}</p>
        </div>
        <Link className="btn btn-dark" to="/meetings/new"><Icon name="mic" size={14} /> {t.home.newMeeting}</Link>
      </div>

      <div className="stats">
        <div className="stat">
          <span className="stat-label">{t.home.openTasks}</span>
          <span className="stat-value">{open.length}</span>
          <Link className="stat-link" to="/tasks">{t.home.viewAll} →</Link>
          <span className="icon-chip" style={{ background: "var(--info-tint)", color: "var(--info)" }}><Icon name="kanban" /></span>
        </div>
        <div className="stat">
          <span className="stat-label">{t.home.toReview}</span>
          <span className="stat-value">{toReview.length}</span>
          {toReview[0] && <Link className="stat-link" to={meetingLink(toReview[0])}>{toReview[0].title || toReview[0].meeting_id} →</Link>}
          <span className="icon-chip" style={{ background: "var(--warning-tint)", color: "var(--warning)" }}><Icon name="list" /></span>
        </div>
        <div className="stat">
          <span className="stat-label">{t.home.myMeetings}</span>
          <span className="stat-value">{meetings.data?.total ?? 0}</span>
          <span className="icon-chip" style={{ background: "var(--success-tint)", color: "var(--success)" }}><Icon name="wave" /></span>
        </div>
      </div>

      <div className="two-col">
        <div className="meetings">
          <div className="meetings-head">
            <h2>{t.home.myMeetings}</h2>
            <input className="search" placeholder={t.home.search} aria-label={t.home.search} value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {meetings.isLoading ? <Spinner label={t.common.loading} /> : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
            : !items.length ? <Empty title={t.home.noMeetings}>{t.home.noMeetingsSub}</Empty>
            : items.map((m) => (
              <Link key={m.meeting_id} className="meeting-row" to={meetingLink(m)}>
                <span className="day" style={{ background: "var(--bg-sunken)" }}>{m.meeting_date?.slice(8, 10)}</span>
                <span className="meeting-main">
                  <span className="meeting-title">{m.title || m.audio?.file_name || m.meeting_id}</span>
                  <span className="meeting-date">
                    {fmtDate(m.meeting_date)} · {m.my_role === "host" ? t.common.host : t.common.member} · {t.meeting.participants(m.participants.length)}
                    {m.is_demo ? ` · ${t.common.demoLabel}` : ""}
                  </span>
                </span>
                <StatusPill m={m} />
                <span className="chevron">›</span>
              </Link>
            ))}
        </div>
        <div className="card box">
          <h2>{t.home.dueSoon} <Link className="lnk" to="/tasks">{t.home.viewAll}</Link></h2>
          {soon.length ? soon.map((x) => (
            <Link key={`${x.meeting.meeting_id}/${x.task_id}`} className="list-row" to="/tasks">
              <span><span className="t">{x.title}</span><small>{x.meeting.title}</small></span>
              <DuePill deadline={x.deadline} />
            </Link>
          )) : <p className="hint">{t.home.noTasks}</p>}
        </div>
      </div>
    </>
  );
}
