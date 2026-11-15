import { useState } from "react";
import { Link } from "react-router-dom";
import { useMeetings } from "@/api/meetings";
import { useMyTasks } from "@/api/tasks";
import { useUser } from "@/app/AuthProvider";
import { daysUntil, fmtDate, fmtDeadline, fmtLongDate, todayIso } from "@/lib/time";
import { Empty, ErrorBox, Icon, Pill, Spinner } from "@/ui";
import { t } from "@/i18n";
import { WorkPill } from "@/features/tasks/MyTasksPage";
import { meetingLink, statusInfo } from "./common";

/** 02 · Home (v2 look, v1 content): stat cards, my meetings, my tasks due soon. Projects and flags come later. */
export function HomePage() {
  const me = useUser();
  const meetings = useMeetings(50);
  const tasks = useMyTasks();
  const [q, setQ] = useState("");
  const all = meetings.data?.items ?? [];
  const items = all.filter((m) => !q || (m.title ?? m.audio?.file_name ?? "").toLowerCase().includes(q.toLowerCase()));
  const open = (tasks.data ?? []).filter((x) => x.work_status !== "done");
  const dueWeek = open.filter((x) => x.deadline && daysUntil(x.deadline) <= 7);
  const soon = [...open].sort((a, b) => (a.deadline ?? "9").localeCompare(b.deadline ?? "9")).slice(0, 5);
  const toConfirm = all.filter((m) => m.my_role === "host" && (m.status === "awaiting_speakers" || m.review_state === "in_review"));

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.home.hello(me.display_name)}</h1>
          <p>{fmtLongDate(todayIso())}</p>
        </div>
        <Link className="btn btn-dark" to="/meetings/new"><Icon name="plus" size={14} /> {t.home.newMeeting}</Link>
      </header>

      <div className="stats">
        <div className="stat">
          <span className="stat-label">{t.home.dueWeek}</span>
          <span className="stat-value">{dueWeek.length}</span>
          <Link className="stat-link" to="/tasks">{t.home.openMyTasks} →</Link>
          <span className="icon-chip" style={{ background: "var(--highlight)", color: "var(--ink-900)" }}><Icon name="kanban" /></span>
        </div>
        <div className="stat">
          <span className="stat-label">{t.home.toConfirm}</span>
          <span className="stat-value">{toConfirm.length}</span>
          {toConfirm[0] && <Link className="stat-link" to={meetingLink(toConfirm[0])}>{t.home.reviewGo} →</Link>}
          <span className="icon-chip" style={{ background: "var(--info-tint)", color: "var(--info)" }}><Icon name="check" /></span>
        </div>
        <div className="stat">
          <span className="stat-label">{t.home.myMeetings}</span>
          <span className="stat-value">{meetings.data?.total ?? 0}</span>
          <span className="icon-chip" style={{ background: "var(--success-tint)", color: "var(--success)" }}><Icon name="wave" /></span>
        </div>
      </div>

      <div className="two-col">
        <section className="card box">
          <h2>
            {t.home.myMeetings}
            <input className="search" placeholder={t.home.search} aria-label={t.home.search} value={q} onChange={(e) => setQ(e.target.value)} />
          </h2>
          {meetings.isLoading ? <Spinner label={t.common.loading} /> : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
            : !items.length ? <Empty title={t.home.noMeetings}>{t.home.noMeetingsSub}</Empty>
            : items.map((m) => {
              const [label, tone] = statusInfo(m);
              return (
                <Link key={m.meeting_id} className="list-row" to={meetingLink(m)}>
                  <span className="row-main">
                    <span className={`day pill p-${tone}`}>{Number(m.meeting_date?.slice(8, 10)) || "–"}</span>
                    <span>
                      <span className="t">{m.title || m.audio?.file_name || m.meeting_id}</span>
                      <small>
                        {fmtDate(m.meeting_date)} · {m.my_role === "host" ? t.common.host : t.common.member} · {t.meeting.participants(m.participants.length)}
                        {m.is_demo ? ` · ${t.common.demoLabel}` : ""}
                      </small>
                    </span>
                  </span>
                  <Pill tone={tone}>{label}</Pill>
                </Link>
              );
            })}
        </section>
        <section className="card box">
          <h2>{t.home.dueSoon} <Link className="lnk" to="/tasks">{t.nav.myTasks} →</Link></h2>
          {soon.length ? soon.map((x) => (
            <Link key={`${x.meeting.meeting_id}/${x.task_id}`} className="list-row" to="/tasks">
              <span>
                <span className="t">{x.title}</span>
                <small>{x.meeting.title || x.meeting.meeting_id} · {x.deadline ? t.home.dueOn(fmtDeadline(x.deadline)) : t.myTasks.noDate}</small>
              </span>
              <WorkPill status={x.work_status} />
            </Link>
          )) : <p className="hint">{t.home.noTasks}</p>}
        </section>
      </div>
    </>
  );
}
