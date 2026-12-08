import { useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { useUserSearch } from "@/api/auth";
import { useServerFlags } from "@/api/meetings";
import { ApiError } from "@/api/client";
import { useMeetings, useSetMeetingProject } from "@/api/meetings";
import type { Meeting, MyTask, ProjectOverview } from "@/api/types";
import { useProjectMember, useProjectOverview } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { asViewed, useViewAs } from "@/app/viewAs";
import { daysUntil, fmtDate, fmtShort } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Avatar, Button, Chip, DuePill, Empty, ErrorBox, Icon, Input, Modal, Pill, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { meetingLink, statusInfo } from "@/features/meetings/common";
import { attachError } from "@/features/meetings/guestNames";
import { WorkPill } from "@/features/tasks/TaskManagerPage";
import { AssigneeList, personStatus } from "@/features/tasks/AssigneeStatus";
import { Avatars, Pbar } from "./ProjectsPage";
import { ProjectForm } from "./ProjectForm";
import { errorText } from "@/api/errorText";

type Tab = "overview" | "meetings" | "tasks" | "members";
const overdue = (x: MyTask) => x.column !== "done" && x.column !== "flagged" && !!x.deadline && daysUntil(x.deadline) < 0;

/** D17: a person filter matches a task when they are ANY of its assignees. */
export const hasAssignee = (x: Pick<MyTask, "assignees">, uid: number) => x.assignees.some((a) => a.user_id === uid);
/** Tasks where this member's OWN part is still open (to do / in progress, not flagged by them). */
export const openFor = (tasks: MyTask[], uid: number) => tasks.filter((x) => x.assignees.some((a) => a.user_id === uid
  && ["todo", "in_progress"].includes(personStatus(a, x.flags) ?? ""))).length;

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

function Overview({ d }: { d: ProjectOverview }) {
  const st = d.project.stats;
  const cnt = (c: string) => d.tasks.filter((x) => x.column === c).length;
  const od = d.tasks.filter(overdue).length;
  return (
    <>
      <div className="two-col">
        <div className="col-stack">
          <section className="card box">
            <h2>{t.project.progress}</h2>
            <div style={{ display: "flex", alignItems: "baseline", gap: 12 }}>
              <span className="big-num">{Math.round(st.progress * 100)}%</span>
              <span style={{ color: "var(--ink-400)", fontWeight: 600 }}>{t.project.doneOf(st.done, st.tasks)}</span>
            </div>
            <div style={{ margin: "12px 0 10px" }}><Pbar pct={st.progress} /></div>
            <div className="chips">
              <Pill tone="success">{cnt("done")} {t.tm.cols.done}</Pill>
              <Pill tone="info">{cnt("in_progress")} {t.tm.cols.in_progress}</Pill>
              <Pill>{cnt("todo")} {t.tm.cols.todo}</Pill>
              <Pill tone="danger">{cnt("flagged")} {t.tm.cols.flagged}</Pill>
              {od > 0 && <Pill tone="warning">{od} {t.project.overdue}</Pill>}
            </div>
            <p className="hint" style={{ marginTop: 10 }}>{t.project.progressHint}</p>
          </section>
          <section className="card box">
            <h2>{t.project.byMember}</h2>
            {d.by_member.map((x) => {
              const pct = x.total ? x.done / x.total : 0;
              return (
                <div key={x.user_id} className="member-row">
                  <Avatar name={x.display_name} id={x.user_id} src={x.avatar_url} size={26} />
                  <span>{x.full_name || x.display_name}</span>
                  <Pbar pct={pct} blue={!(x.total && pct >= 0.75)} />
                  <span className="r">{t.project.doneCount(x.done, x.total)}</span>
                </div>
              );
            })}
          </section>
        </div>
        <section className="card box">
          <h2>{t.project.summary}</h2>
          <span className="hint">{t.project.summaryHint}</span>
          {d.summaries.length ? d.summaries.map((s) => (
            <div key={s.meeting_id}>
              <div className="kicker">{(s.title || s.meeting_id).toUpperCase()} · {fmtShort(s.meeting_date)}</div>
              <ul style={{ margin: "4px 0 0", paddingLeft: 18, lineHeight: 1.6 }}>
                {s.summary.split(/(?<=\.)\s+/).map((p) => p.trim()).filter(Boolean).slice(0, 5).map((p, i) => <li key={i}>{p}</li>)}
              </ul>
              <Link className="link-btn" to={`/meetings/${s.meeting_id}?tab=summary`}>{t.meeting.tabs.summary} →</Link>
            </div>
          )) : <p className="hint">{t.project.noSummary}</p>}
        </section>
      </div>
      <section className="card box"><h2>{t.project.meetings}</h2><MeetingList items={d.meetings.slice(0, 4)} /></section>
    </>
  );
}

function Tasks({ d, owner, meId }: { d: ProjectOverview; owner: boolean; meId: number }) {
  const [who, setWho] = useState<number | "all" | "none">("all");
  const [st, setSt] = useState<string>("any");
  const list = d.tasks.filter((x) => (who === "all" || (who === "none" ? !x.assignees.some((a) => a.user_id || a.guest_id) : hasAssignee(x, who)))
    && (st === "any" || (st === "overdue" ? overdue(x) : x.column === st)));
  const statuses: [string, string][] = [["any", t.project.any], ["todo", t.tm.cols.todo], ["in_progress", t.tm.cols.in_progress],
    ["done", t.tm.cols.done], ["flagged", t.tm.cols.flagged], ["overdue", t.project.overdue]];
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
          <span>{t.project.status}</span>
          <div className="chips">{statuses.map(([k, l]) => <Chip key={k} pressed={st === k} onClick={() => setSt(k)}>{l}</Chip>)}</div>
        </div>
      </div>
      <section className="card" style={{ padding: "8px 12px" }}>
        {list.length ? (
          <table className="tbl">
            <thead><tr><th>{t.cols.task}</th><th>{t.cols.assignee}</th><th>{t.cols.deadline}</th><th>{t.cols.status}</th><th /></tr></thead>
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
                  <td><DuePill deadline={x.deadline} done={x.column === "done"} /></td>
                  <td><WorkPill status={x.column} /></td>
                  <td style={{ textAlign: "right" }}>{x.column === "flagged" && (owner || x.meeting.host?.user_id === meId) && <Link className="btn btn-soft btn-sm" to="/flags">{t.project.resolve}</Link>}</td>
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
  const open = (uid: number) => openFor(d.tasks, uid);
  const fail = (e: unknown) => toast(errorText(e));
  return (
    <>
      <section className="card" style={{ padding: "8px 12px" }}>
        <table className="tbl">
          <thead><tr><th>{t.project.colMember}</th><th>{t.project.colRole}</th><th>{t.project.colOpen}</th><th /></tr></thead>
          <tbody>
            {d.project.members.map((m) => (
              <tr key={m.user_id}>
                <td className="t"><span className="who-cell"><Avatar name={m.display_name} id={m.user_id} src={m.avatar_url} size={28} /> <span>{m.full_name || m.display_name}<small>{m.email}</small></span></span></td>
                <td>{m.role === "owner" ? <Pill tone="info">{t.project.owner}</Pill> : <Pill>{t.project.member}</Pill>}</td>
                <td>{open(m.user_id)}</td>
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

/** 13 · Project overview (v2): progress, by member, summaries, meetings, tasks, members. Members see it; the owner
 *  edits settings and members. */
export function ProjectPage() {
  const { id = "0" } = useParams();
  const pid = Number(id);
  const me = useUser();
  const [params, setParams] = useSearchParams();
  const tab = (["overview", "meetings", "tasks", "members"].includes(params.get("tab") ?? "") ? params.get("tab") : "overview") as Tab;
  const q = useProjectOverview(pid);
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
      <div><div className="crumbs"><Link to="/projects">{t.projects.title}</Link> / {p.name}</div></div>
      <header className="page-head" style={{ marginTop: -12 }}>
        <div>
          <h1 className="page-title">{p.name}</h1>
          <p>{p.description ?? ""}{p.start_date ? ` · ${fmtShort(p.start_date)} – ${fmtShort(p.end_date)}` : ""}{p.archived ? ` · ${t.projects.archivedPill}` : ""}</p>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <Avatars people={p.members} size={28} />
          {owner && <Button variant="outline" onClick={() => setSettings(true)}><Icon name="settings" size={16} /> {t.project.settings}</Button>}
          {!p.archived && <Link className="btn btn-dark" to={`/meetings/new?project=${p.project_id}`}><Icon name="plus" size={16} /> {t.project.newMeeting}</Link>}
        </div>
      </header>
      <nav className="tabs" aria-label={t.project.sections}>
        {tabs.map(([k, l]) => (
          <button key={k} type="button" className={`tab ${tab === k ? "active" : ""}`} aria-current={tab === k ? "page" : undefined}
                  onClick={() => setParams(k === "overview" ? {} : { tab: k }, { replace: true })}>{l}</button>
        ))}
      </nav>
      {tab === "overview" && <Overview d={d} />}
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
