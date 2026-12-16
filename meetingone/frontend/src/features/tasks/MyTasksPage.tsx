import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMeeting } from "@/api/meetings";
import type { FlagReason, MyTask } from "@/api/types";
import { useFlagTask, useMyTasks, useWithdrawFlag } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { fmtAgo } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Button, Chip, Menu, DuePill, Empty, ErrorBox, Modal, Select, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { FlagPill } from "./AssigneeStatus";
import { errorText } from "@/api/errorText";
import { projectInitials } from "@/lib/projectInitials";

const REASONS: FlagReason[] = ["not_my_task", "wrong_description", "wrong_deadline", "not_a_task", "blocked", "other"];

/** D17: names of the OTHER assignees who flagged this task (my own flag is `task.flag`); null when none. */
export function othersFlagged(task: Pick<MyTask, "flag" | "flags">): string | null {
  const names = (task.flags ?? []).filter((f) => f.flag_id !== task.flag?.flag_id).map((f) => f.by?.display_name ?? "?");
  return names.length ? names.join(", ") : null;
}

const key = (x: MyTask) => `${x.meeting.meeting_id}/${x.task_id}`;
const byDeadline = (a: MyTask, b: MyTask) => (a.deadline ?? "9").localeCompare(b.deadline ?? "9");

/** Row actions: a flagged task keeps its Withdraw button; otherwise one ⋯ menu with Flag / Open meeting. */
function Actions({ task, onFlag, onWithdraw }: { task: MyTask; onFlag: () => void; onWithdraw: () => void }) {
  const navigate = useNavigate();
  if (task.flag) return <Button variant="soft" size="sm" title={t.tm.sent(fmtAgo(task.flag.created_at))} onClick={onWithdraw}>{t.tm.withdraw}</Button>;
  return (
    <Menu compact label={`${t.v3.more}: ${task.title}`} items={[
      { label: t.tm.flag, danger: true, onSelect: onFlag },
      { label: t.tm.openMeeting, onSelect: () => navigate(`/meetings/${task.meeting.meeting_id}?tab=tasks`) },
    ]} />
  );
}

function FlagCell({ task }: { task: MyTask }) {
  if (task.flag) {
    return (
      <span className="flag-cell">
        <FlagPill />
        <small>{t.tm.reasons[task.flag.reason]}{task.flag.suggested ? ` · ${t.tm.suggested(task.flag.suggested.display_name)}` : ""} · {t.tm.waiting}</small>
      </span>
    );
  }
  const others = othersFlagged(task);
  return others ? <small className="bad">{t.tm.otherFlagged(others)}</small> : null;
}

function FlagDialog({ task, onClose }: { task: MyTask; onClose: () => void }) {
  const flag = useFlagTask();
  const toast = useToast();
  const [reason, setReason] = useState<FlagReason | null>(null);
  const [note, setNote] = useState("");
  const [sugg, setSugg] = useState("");
  const [err, setErr] = useState(false);
  const host = task.meeting.host?.display_name ?? t.common.host;
  // people the task could go to instead: the meeting's other participants (server checks again)
  const people = useParticipants(task);
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={t.tm.flagTitle} description={t.tm.flagSub(host)}
      footer={<>
        <Button variant="outline" onClick={onClose}>{t.common.cancel}</Button>
        <Button busy={flag.isPending} onClick={() => {
          if (!reason) return setErr(true);
          flag.mutate({ task, reason, note: note.trim() || null, suggested_user_id: sugg ? Number(sugg) : null }, {
            onSuccess: () => { toast(t.tm.flagSent); onClose(); },
            onError: (e) => toast(errorText(e)),
          });
        }}>{t.tm.send}</Button>
      </>}>
      <div className="task-name">
        {task.title}
        <div className="hint" style={{ marginTop: 6, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {task.project?.name ?? t.project.noProject} · {task.meeting.title || task.meeting.meeting_date} <DuePill deadline={task.deadline} />
        </div>
      </div>
      <div className="field">
        <span className="field-label">{t.tm.whatWrong} <span className="req">*</span></span>
        <div className="reason-list" role="radiogroup" aria-label={t.tm.whatWrong}>
          {REASONS.map((r) => (
            <button key={r} type="button" className="reason" role="radio" aria-checked={reason === r} aria-pressed={reason === r}
                    onClick={() => { setReason(r); setErr(false); }}>{t.tm.reasons[r]}</button>
          ))}
        </div>
      </div>
      {err && <p className="err-text" role="alert">{t.tm.errReason}</p>}
      <div className="field">
        <label className="field-label" htmlFor="fNote">{t.tm.noteHost}</label>
        <textarea className="input" id="fNote" maxLength={500} placeholder={t.tm.noteHostPh} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
      <div className="field">
        <span className="field-label">{t.tm.suggest} <span className="opt">{t.tm.optional}</span></span>
        <Select className="input-sel" aria-label={t.tm.suggest} value={sugg} onChange={setSugg} emptyLabel={t.tm.noSuggestion} options={people} />
      </div>
      <p className="hint">{t.tm.stays}</p>
    </Modal>
  );
}

function useParticipants(task: MyTask) {
  const me = useUser();
  const m = useMeeting(task.meeting.meeting_id);
  return (m.data?.participants ?? []).filter((p) => p.user_id !== me.user_id).map((p) => ({ value: String(p.user_id), label: p.full_name || p.display_name }));
}

/** 14 · My tasks (D20): every confirmed task assigned to me, from every project, read-only. Work status and the
 *  board were removed (tasks are managed in Notion after export); here I can only flag a wrong task for the host. */
export function MyTasksPage() {
  const q = useMyTasks();
  const withdraw = useWithdrawFlag();
  const toast = useToast();
  const [proj, setProj] = useState<number | "all">("all");
  const [flagging, setFlagging] = useState<MyTask | null>(null);
  const all = q.data?.items ?? [];
  const items = all.filter((x) => proj === "all" || x.project?.project_id === proj).sort(byDeadline);
  const groups = items.reduce<{ key: string; label: string; projectId: number | null; rows: MyTask[] }[]>((result, task) => {
    const projectId = task.project?.project_id ?? null;
    const key = projectId == null ? "none" : String(projectId);
    let group = result.find((candidate) => candidate.key === key);
    if (!group) {
      group = { key, label: task.project?.name ?? t.project.noProject, projectId, rows: [] };
      result.push(group);
    }
    group.rows.push(task);
    return result;
  }, []);
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.tm.title}</h1>
          <p>{t.tm.sub}</p>
        </div>
      </header>
      <div className="chips" role="group" aria-label={t.tm.filterProject}>
        <Chip pressed={proj === "all"} onClick={() => setProj("all")}>{t.tm.allProjects}</Chip>
        {(q.data?.projects ?? []).map((p) => (
          <Chip key={p.project_id} pressed={proj === p.project_id} onClick={() => setProj(p.project_id)}>{p.name}</Chip>
        ))}
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} />
        : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : !all.length ? <section className="card empty"><Empty title={t.tm.empty}>{t.tm.emptySub}</Empty></section>
        : (
          <div className="my-task-groups">
            {groups.map((group) => (
              <section className="card my-task-group" key={group.key}>
                <header className="my-task-group-head">
                  <span className={`project-mark p${groups.indexOf(group) % 5}`}>{projectInitials(group.label)}</span>
                  <div><h2>{group.projectId ? <Link to={`/projects/${group.projectId}`}>{group.label}</Link> : group.label}</h2><small>{t.tm.colProject} · {group.rows.length}</small></div>
                  {group.projectId && <Link className="my-task-group-open" to={`/projects/${group.projectId}`}>{t.redesign.openProject} <span aria-hidden="true">↗</span></Link>}
                </header>
                <div className="my-task-list">
                  {group.rows.map((x) => (
                    <article className="my-task-row" key={key(x)}>
                      <div className="my-task-copy">
                        <b>{x.title}</b>
                        <small><Link to={`/meetings/${x.meeting.meeting_id}?tab=tasks`}>{x.meeting.title || x.meeting.meeting_date}</Link>{" · "}{x.evidence.slice(0, 1).map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={x.meeting.meeting_id} ev={e} />)}</small>
                        <FlagCell task={x} />
                      </div>
                      <DuePill deadline={x.deadline} />
                      <Actions task={x} onFlag={() => setFlagging(x)}
                        onWithdraw={() => withdraw.mutate(x, { onSuccess: () => toast(t.tm.withdrawn), onError: (e) => toast(errorText(e)) })} />
                    </article>
                  ))}
                </div>
              </section>
            ))}
          </div>
        )}
      {flagging && <FlagDialog task={flagging} onClose={() => setFlagging(null)} />}
    </>
  );
}
