import { useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useUserSearch } from "@/api/auth";
import { useServerFlags } from "@/api/meetings";
import { ApiError } from "@/api/client";
import { useMeetings, useSetMeetingProject } from "@/api/meetings";
import { planPhase, useNowVN, usePlans } from "@/api/plans";
import type { Meeting, MeetingPlan, MyTask, ProjectOverview } from "@/api/types";
import { useProjectMember, useProjectOverview } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { asViewed, useViewAs } from "@/app/viewAs";
import { fmtDate, fmtShort } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Avatar, Badge, Button, Chip, DuePill, Empty, ErrorBox, Icon, Input, Menu, Modal, Pill, Spinner, useToast } from "@/ui";
import { initials } from "@/ui/Avatar";
import { projectTone } from "@/features/meetings/HomePage";
import { t } from "@/i18n";
import { meetingLink, statusInfo } from "@/features/meetings/common";
import { attachError } from "@/features/meetings/guestNames";
import { AssigneeList } from "@/features/tasks/AssigneeStatus";
import { TrelloLink, TrelloLinkBanner } from "@/features/meetings/TrelloExport";
import { ProjectForm } from "./ProjectForm";
import { errorText } from "@/api/errorText";

type Tab = "overview" | "meetings" | "tasks" | "members";

/** D17: a person filter matches a task when they are ANY of its assignees. */
export const hasAssignee = (x: Pick<MyTask, "assignees">, uid: number) => x.assignees.some((a) => a.user_id === uid);
/** How many of the project's tasks this member is on (any part). */
export const tasksFor = (tasks: MyTask[], uid: number) => tasks.filter((x) => hasAssignee(x, uid)).length;
const isFlagged = (x: MyTask) => x.flags.length > 0;

const meetingName = (m: Meeting) => m.title || m.audio?.file_name || m.meeting_id;

/** Host only: take the meeting out of the project (the meeting and its tasks stay). */
function DetachButton({ m }: { m: Meeting }) {
  const set = useSetMeetingProject(m.meeting_id);
  const toast = useToast();
  return (
    <Button variant="soft" size="sm" busy={set.isPending}
            onClick={() => window.confirm(t.attach.detachConfirm(meetingName(m))) && set.mutate(null, {
              onSuccess: () => toast(t.attach.detached),
              onError: (e) => toast(attachError(e) ?? t.common.networkError),
            })}>
      {t.attach.detach}
    </Button>
  );
}

function AttachRow({ m, projectId }: { m: Meeting; projectId: number }) {
  const set = useSetMeetingProject(m.meeting_id);
  const toast = useToast();
  return (
    <div className="list-row">
      <span>
        <span className="t">{meetingName(m)}</span>
        <small>{fmtDate(m.meeting_date)} · {statusInfo(m)[0]}</small>
      </span>
      <Button variant="outline" size="sm" busy={set.isPending}
              onClick={() => set.mutate(projectId, {
                onSuccess: () => toast(t.attach.added),
                onError: (e) => toast(attachError(e) ?? t.common.networkError),
              })}>
        {t.attach.add}
      </Button>
    </div>
  );
}

/** Meetings I host that are in no project yet (client filter of GET /meetings?limit=100). Unless I own the project,
 *  only meetings its owner took part in: the server refuses the others (403). */
function AttachMeetingDialog({ projectId, ownerId, onClose }: { projectId: number; ownerId: number | null; onClose: () => void }) {
  const meetings = useMeetings(100);
  const me = useUser();
  const free = (meetings.data?.items ?? []).filter((m) => m.my_role === "host" && !m.project
    && (ownerId == null || ownerId === me.user_id || m.participants.some((x) => x.user_id === ownerId)));
  return (
    <Modal open wide onOpenChange={(o) => !o && onClose()} title={t.attach.addExisting} description={t.attach.addExistingSub}
           footer={<Button variant="outline" onClick={onClose}>{t.common.close}</Button>}>
      {meetings.isLoading ? <Spinner label={t.common.loading} /> : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
        : free.length ? <div style={{ maxHeight: 360, overflow: "auto" }}>{free.map((m) => <AttachRow key={m.meeting_id} m={m} projectId={projectId} />)}</div>
        : <p className="hint">{t.attach.noCandidates}</p>}
    </Modal>
  );
}

export function MeetingList({ items, detach }: { items: Meeting[]; detach?: boolean }) {
  if (!items.length) return <Empty title={t.project.noMeetings}>{t.project.noMeetingsSub}</Empty>;
  return (
    <>
      {items.map((m) => {
        const [label, tone] = statusInfo(m);
        const n = (m.task_counts?.total ?? 0) - (m.task_counts?.rejected ?? 0);
        const link = (
          <Link key={m.meeting_id} className="list-row" to={meetingLink(m)} style={detach ? { flex: 1 } : undefined}>
            <span className="row-main">
              <span className={`day pill p-${tone}`}>{Number(m.meeting_date?.slice(8, 10)) || "–"}</span>
              <span>
                <span className="t">{m.title || m.audio?.file_name || m.meeting_id}</span>
                <small>
                  {fmtDate(m.meeting_date)} · {t.project.hostShort(m.host?.display_name ?? "?")} · {m.review_state === "in_review" ? t.project.waiting(n) : t.project.tasksN(n)}
                </small>
              </span>
            </span>
            <Pill tone={tone}>{label}</Pill>
          </Link>
        );
        return detach && m.my_role === "host"
          ? <div key={m.meeting_id} style={{ display: "flex", alignItems: "center", gap: 10 }}>{link}<DetachButton m={m} /></div>
          : link;
      })}
    </>
  );
}

/** Figma "Dòng thời gian" row: a date tile (month + day), title, "date · host · tasks", the status chip. */
function TimelineRow({ m }: { m: Meeting }) {
  const [label, tone] = statusInfo(m);
  const n = (m.task_counts?.total ?? 0) - (m.task_counts?.rejected ?? 0);
  const d = m.meeting_date;
  return (
    <Link className="tl-item" to={meetingLink(m)}>
      <span className="dt"><small>{d ? t.fig.monthShort(Number(d.slice(5, 7))) : ""}</small><b>{d ? d.slice(8, 10) : "–"}</b></span>
      <span className="tl-t">
        <b>{meetingName(m)}</b>
        <small>{fmtDate(d)} · {t.project.hostShort(m.host?.display_name ?? "?")} · {m.review_state === "in_review" ? t.project.waiting(n) : t.project.tasksN(n)}</small>
      </span>
      <Badge tone={tone}>{label}</Badge>
    </Link>
  );
}

/** A planned meeting in the project timeline: time tile today (dark) or date tile, "when · host", "Upcoming" / "Live". */
function PlanTimelineRow({ p, now }: { p: MeetingPlan; now: string }) {
  const live = planPhase(p, now) === "live";
  const today = p.starts_at.slice(0, 10) === now.slice(0, 10);
  return (
    <Link className="tl-item" to={`/plans/${p.plan_id}`}>
      {today ? <span className="dt time">{p.starts_at.slice(11, 16)}</span>
        : <span className="dt"><small>{t.fig.monthShort(Number(p.starts_at.slice(5, 7)))}</small><b>{p.starts_at.slice(8, 10)}</b></span>}
      <span className="tl-t">
        <b>{p.title}</b>
        <small>{fmtDate(p.starts_at)}, {p.starts_at.slice(11, 16)}–{p.ends_at.slice(11, 16)} · {p.my_role === "organizer" ? t.plans.youHost : t.plans.hosts(p.organizer?.display_name ?? "?")}</small>
      </span>
      <span className={`pill ${live ? "p-info" : "p-neutral"} tl-pill`}>{live ? t.plans.live : t.plans.upcomingBadge}</span>
    </Link>
  );
}

/** Figma "Project Detail / Owner": timeline of meetings and tasks per member on the left; the meeting summaries and
 *  the members on the right. */
function Overview({ d, onMembers }: { d: ProjectOverview; onMembers: () => void }) {
  const st = d.project.stats;
  const now = useNowVN();
  const plans = usePlans({ from: now.slice(0, 10), project_id: d.project.project_id });
  const upcoming = (plans.data?.items ?? []).filter((x) => planPhase(x, now) !== "ended").slice(0, 4);
  return (
    <div className="pd-grid">
      <div className="col-stack">
        <section className="card pd-card" aria-labelledby="pd-tl">
          <h2 id="pd-tl" className="sec-label">{t.fig.timeline}</h2>
          {upcoming.length > 0 && (
            <>
              <h3 className="pd-sub">{t.plans.upcoming}</h3>
              <div className="tl-list">{upcoming.map((x) => <PlanTimelineRow key={x.plan_id} p={x} now={now} />)}</div>
            </>
          )}
          {d.meetings.length ? (
            <>
              <h3 className="pd-sub">{t.fig.pastMeetings}</h3>
              <div className="tl-list">{d.meetings.slice(0, 6).map((m) => <TimelineRow key={m.meeting_id} m={m} />)}</div>
            </>
          ) : !upcoming.length && <Empty title={t.project.noMeetings}>{t.project.noMeetingsSub}</Empty>}
        </section>
        <section className="card pd-card" aria-labelledby="pd-bm">
          <h2 id="pd-bm" className="sec-label">{t.fig.tasksByMember}</h2>
          <table className="pd-table">
            <thead><tr><th>{t.project.colMember}</th><th className="num">{t.fig.colTotal}</th><th className="num">{t.fig.colFlags}</th></tr></thead>
            <tbody>
              {d.by_member.map((x) => (
                <tr key={x.user_id}>
                  <td><span className="who-cell"><Avatar name={x.display_name} id={x.user_id} src={x.avatar_url} size={24} /> {x.display_name}</span></td>
                  <td className="num">{x.total}</td>
                  <td className="num">{x.flagged > 0 ? <span className="num-chip">{x.flagged}</span> : 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="hint">{t.projects.meetingsTasks(st.meetings, st.tasks)} · {t.project.taskHint}</p>
        </section>
      </div>
      <div className="col-stack">
        <section className="card pd-card" aria-labelledby="pd-sum">
          <h2 id="pd-sum" className="sec-label">{t.project.summary}</h2>
          {d.summaries.length ? d.summaries.map((s) => (
            <div key={s.meeting_id} className="pd-summary">
              <div className="kicker">{s.title || s.meeting_id} · {fmtShort(s.meeting_date)}</div>
              <ul>
                {s.summary.split(/(?<=\.)\s+/).map((p) => p.trim()).filter(Boolean).slice(0, 5).map((p, i) => <li key={i}>{p}</li>)}
              </ul>
              <Link className="link-btn" to={`/meetings/${s.meeting_id}?tab=summary`}>{t.meeting.tabs.summary} →</Link>
            </div>
          )) : <p className="hint">{t.project.noSummary}</p>}
        </section>
        <section className="card pd-card" aria-labelledby="pd-mem">
          <div className="sec-head">
            <h2 id="pd-mem" className="sec-label">{t.project.tabs.members(d.project.members.length)}</h2>
            <button type="button" className="link-btn" onClick={onMembers}>{t.fig.manage}</button>
          </div>
          <ul className="pd-members">
            {d.project.members.map((m) => (
              <li key={m.user_id}>
                <Avatar name={m.display_name} id={m.user_id} src={m.avatar_url} size={32} />
                <b>{m.display_name}</b>
                <small>{m.role === "owner" ? t.project.owner : t.project.member}</small>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}

function Tasks({ d, owner, meId }: { d: ProjectOverview; owner: boolean; meId: number }) {
  const [who, setWho] = useState<number | "all" | "none">("all");
  const [st, setSt] = useState<"any" | "flagged">("any");
  const list = d.tasks.filter((x) => (who === "all" || (who === "none" ? !x.assignees.some((a) => a.user_id || a.guest_id) : hasAssignee(x, who)))
    && (st === "any" || isFlagged(x)));
  const statuses: ["any" | "flagged", string][] = [["any", t.project.any], ["flagged", t.tm.flagged]];
  return (
    <>
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div className="filter-row">
          <span>{t.project.person}</span>
          <div className="chips">
            <Chip pressed={who === "all"} onClick={() => setWho("all")}>{t.project.all}</Chip>
            {d.project.members.map((m) => <Chip key={m.user_id} pressed={who === m.user_id} onClick={() => setWho(m.user_id)}>{m.display_name}</Chip>)}
          </div>
        </div>
        <div className="filter-row">
          <span>{t.project.flagFilter}</span>
          <div className="chips">{statuses.map(([k, l]) => <Chip key={k} pressed={st === k} onClick={() => setSt(k)}>{l}</Chip>)}</div>
        </div>
      </div>
      <section className="card" style={{ padding: "8px 12px" }}>
        {list.length ? (
          <table className="tbl">
            <thead><tr><th>{t.cols.task}</th><th>{t.cols.assignee}</th><th>{t.cols.deadline}</th><th /></tr></thead>
            <tbody>
              {list.map((x) => (
                <tr key={`${x.meeting.meeting_id}/${x.task_id}`}>
                  <td className="t">
                    {x.title}
                    <small>
                      {x.meeting.title || x.meeting.meeting_date} · {x.evidence.slice(0, 1).map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={x.meeting.meeting_id} ev={e} />)}
                    </small>
                  </td>
                  <td><AssigneeList rows={x.assignees} flags={x.flags} /></td>
                  <td><DuePill deadline={x.deadline} /></td>
                  <td style={{ textAlign: "right" }}>
                    <span className="tm-act">
                      <TrelloLink url={x.trello_url} title={x.title} />
                      {isFlagged(x) && (owner || x.meeting.host?.user_id === meId) && <Link className="btn btn-soft btn-sm" to="/flags">{t.project.resolve}</Link>}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title={t.project.noMatch}>{t.project.noMatchSub}</Empty>}
      </section>
    </>
  );
}

function Members({ d, owner }: { d: ProjectOverview; owner: boolean }) {
  const member = useProjectMember(d.project.project_id);
  const toast = useToast();
  const [q, setQ] = useState("");
  const search = useUserSearch(q);
  const { privateDirectory } = useServerFlags();
  const others = (search.data ?? []).filter((u) => !d.project.members.some((m) => m.user_id === u.user_id));
  const fail = (e: unknown) => toast(errorText(e));
  return (
    <>
      <section className="card" style={{ padding: "8px 12px" }}>
        <table className="tbl">
          <thead><tr><th>{t.project.colMember}</th><th>{t.project.colRole}</th><th>{t.project.colTasks}</th><th /></tr></thead>
          <tbody>
            {d.project.members.map((m) => (
              <tr key={m.user_id}>
                <td className="t"><span className="who-cell"><Avatar name={m.display_name} id={m.user_id} src={m.avatar_url} size={28} /> <span>{m.full_name || m.display_name}<small>{m.email}</small></span></span></td>
                <td>{m.role === "owner" ? <Pill tone="info">{t.project.owner}</Pill> : <Pill>{t.project.member}</Pill>}</td>
                <td>{tasksFor(d.tasks, m.user_id)}</td>
                <td style={{ textAlign: "right" }}>
                  {owner && m.role !== "owner" && (
                    <Button variant="danger-outline" size="sm" disabled={member.isPending}
                      onClick={() => window.confirm(t.project.removeConfirm(m.display_name)) && member.mutate({ userId: m.user_id, add: false }, { onSuccess: () => toast(t.project.removed), onError: fail })}>
                      {t.project.remove}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {owner && (
        <section className="card box">
          <h2>{t.project.addMember}</h2>
          <Input aria-label={t.newMeeting.peopleSearch} placeholder={t.newMeeting.peopleSearch} value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 420 }} />
          {q && others.length > 0 && (
            <div className="people-results" style={{ maxWidth: 420 }}>
              {others.map((u) => (
                <button key={u.user_id} type="button" onClick={() => member.mutate({ userId: u.user_id, add: true }, { onSuccess: () => { toast(t.project.added); setQ(""); }, onError: fail })}>
                  <Avatar name={u.display_name} id={u.user_id} src={u.avatar_url} />
                  <span className="flex-1"><b>{u.display_name}</b> <small>{u.full_name} · {u.email}</small></span>
                  <small>{u.has_voice_sample ? t.newMeeting.hasVoice : t.newMeeting.noVoice}</small>
                </button>
              ))}
            </div>
          )}
          <p className="hint" style={{ marginTop: 8 }}>{t.project.addHint}</p>
          {privateDirectory && <p className="hint">{t.newMeeting.peopleExact}</p>}
        </section>
      )}
    </>
  );
}

/** 13 · Project overview (v2): task and flag counts, by member, summaries, meetings, tasks, members. Members see it; the owner
 *  edits settings and members. */
export function ProjectPage() {
  const { id = "0" } = useParams();
  const pid = Number(id);
  const me = useUser();
  const [params, setParams] = useSearchParams();
  const tab = (["overview", "meetings", "tasks", "members"].includes(params.get("tab") ?? "") ? params.get("tab") : "overview") as Tab;
  const q = useProjectOverview(pid);
  const nav = useNavigate();
  const view = useViewAs();
  const [settings, setSettings] = useState(false);
  const [attach, setAttach] = useState(false);
  if (q.isError) return q.error instanceof ApiError && q.error.status === 404 ? <Navigate to="/projects" replace /> : <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Spinner label={t.common.loading} />;
  // "View as participant" (demo): my hosted meetings show as a member's, so host-only actions are hidden
  const d = { ...q.data, meetings: q.data.meetings.map((m) => asViewed(m, view)) };
  const p = d.project;
  const owner = p.owner?.user_id === me.user_id;
  const tabs: [Tab, string][] = [["overview", t.project.tabs.overview], ["meetings", t.project.tabs.meetings(d.meetings.length)],
    ["tasks", t.project.tabs.tasks(d.tasks.length)], ["members", t.project.tabs.members(p.members.length)]];
  return (
    <>
      <div className="crumbs"><Link to="/projects">{t.projects.title}</Link><Icon name="chevron-right" size={14} />{p.name}</div>
      <header className="pd-head">
        <span className={`hp-av tone-${projectTone(p.project_id)}`} aria-hidden="true">{initials(p.name)}</span>
        <div className="pd-title">
          <div className="pd-title-row">
            <h1 className="page-title">{p.name}</h1>
            <span className={`pill ${owner ? "p-danger" : "p-neutral"}`}>{owner ? t.project.owner : t.project.member}</span>
            {p.archived && <span className="pill p-neutral">{t.projects.archivedPill}</span>}
          </div>
          <div className="pd-meta">
            <span className="prow-avs">{p.members.slice(0, 7).map((m) => <Avatar key={m.user_id} name={m.display_name} id={m.user_id} src={m.avatar_url} size={32} />)}</span>
            <span>{t.fig.people(p.members.length)} · {t.fig.meetingsN(d.meetings.length)}{p.start_date ? ` · ${fmtShort(p.start_date)} – ${fmtShort(p.end_date)}` : ""}</span>
          </div>
          {p.description && <p className="pd-desc">{p.description}</p>}
        </div>
        <div className="pd-actions">
          <a className="btn btn-outline btn-sm" href="https://trello.com" target="_blank" rel="noopener noreferrer">
            {t.trello.openBoard} <Icon name="external" size={14} />
          </a>
          {!p.archived && <Link className="btn btn-dark" to={`/plans/new?project=${p.project_id}`}><Icon name="plus" size={18} /> {t.plans.scheduleForProject}</Link>}
          <Menu label={t.v3.more} items={[
            !p.archived && { label: t.fig.upload, onSelect: () => nav(`/meetings/new?project=${p.project_id}`) },
            owner && { label: t.project.settings, onSelect: () => setSettings(true) },
          ]} />
        </div>
      </header>
      {!me.trello_username && <TrelloLinkBanner text={t.trello.linkBannerProject} />}
      <nav className="tabs" aria-label={t.project.sections}>
        {tabs.map(([k, l]) => (
          <button key={k} type="button" className={`tab ${tab === k ? "active" : ""}`} aria-current={tab === k ? "page" : undefined}
                  onClick={() => setParams(k === "overview" ? {} : { tab: k }, { replace: true })}>{l}</button>
        ))}
      </nav>
      {tab === "overview" && <Overview d={d} onMembers={() => setParams({ tab: "members" }, { replace: true })} />}
      {tab === "meetings" && (
        <section className="card box">
          <div className="box-head">
            <h2>{t.project.meetings}</h2>
            {!p.archived && view === "host" && <Button variant="outline" size="sm" onClick={() => setAttach(true)}><Icon name="plus" size={14} /> {t.attach.addExisting}</Button>}
          </div>
          <MeetingList items={d.meetings} detach />
        </section>
      )}
      {tab === "tasks" && <Tasks d={d} owner={owner} meId={me.user_id} />}
      {tab === "members" && <Members d={d} owner={owner} />}
      {settings && <ProjectForm project={p} onClose={() => setSettings(false)} />}
      {attach && <AttachMeetingDialog projectId={p.project_id} ownerId={p.owner?.user_id ?? null} onClose={() => setAttach(false)} />}
    </>
  );
}
