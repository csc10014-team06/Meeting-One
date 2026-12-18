import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMeeting } from "@/api/meetings";
import type { FlagReason, MyTask } from "@/api/types";
import { useFlagTask, useMyTasks, useWithdrawFlag } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { fmtAgo } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Button, Chip, Menu, DuePill, Empty, ErrorBox, Icon, Modal, Select, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { FlagPill } from "./AssigneeStatus";
import { TrelloLink, TrelloLinkBanner } from "@/features/meetings/TrelloExport";
import { errorText } from "@/api/errorText";

const REASONS: FlagReason[] = ["not_my_task", "wrong_description", "wrong_deadline", "not_a_task", "blocked", "other"];

/** D17: names of the OTHER assignees who flagged this task (my own flag is `task.flag`); null when none. */
export function othersFlagged(task: Pick<MyTask, "flag" | "flags">): string | null {
  const names = (task.flags ?? []).filter((f) => f.flag_id !== task.flag?.flag_id).map((f) => f.by?.display_name ?? "?");
  return names.length ? names.join(", ") : null;
}

const key = (x: MyTask) => `${x.meeting.meeting_id}/${x.task_id}`;
const byDeadline = (a: MyTask, b: MyTask) => (a.deadline ?? "9").localeCompare(b.deadline ?? "9");

function loadHidden(userId: number): Set<string> {
  try {
    const raw = localStorage.getItem(`mo_hidden_tasks_${userId}`);
    return new Set(raw ? (JSON.parse(raw) as string[]) : []);
  } catch {
    return new Set();
  }
}

function saveHidden(userId: number, ids: Set<string>) {
  try {
    localStorage.setItem(`mo_hidden_tasks_${userId}`, JSON.stringify([...ids]));
  } catch {
    // ignore storage errors
  }
}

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
  const me = useUser();
  const q = useMyTasks();
  const withdraw = useWithdrawFlag();
  const toast = useToast();
  const [proj, setProj] = useState<number | "all">("all");
  const [showHidden, setShowHidden] = useState(false);
  const [hidden, setHidden] = useState<Set<string>>(() => loadHidden(me.user_id));
  const [flagging, setFlagging] = useState<MyTask | null>(null);
  const all = q.data?.items ?? [];
  const toggleHide = (x: MyTask) => {
    const k = key(x);
    setHidden((prev) => {
      const next = new Set(prev);
      const wasHidden = next.has(k);
      if (wasHidden) next.delete(k);
      else next.add(k);
      saveHidden(me.user_id, next);
      toast(wasHidden ? t.tm.unhiddenToast : t.tm.hiddenToast);
      if (wasHidden && !all.some((item) => next.has(key(item)))) setShowHidden(false);
      return next;
    });
  };
  const hiddenCount = all.filter((x) => hidden.has(key(x))).length;
  const items = all
    .filter((x) => (proj === "all" || x.project?.project_id === proj) && (showHidden ? hidden.has(key(x)) : !hidden.has(key(x))))
    .sort(byDeadline);
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.tm.title}</h1>
          <p>{t.trello.myTasksNote}</p>
        </div>
        <a className="btn btn-outline btn-sm" href="https://trello.com" target="_blank" rel="noopener noreferrer">
          {t.trello.openTrello} <Icon name="external" size={14} />
        </a>
      </header>
      {!me.trello_username && <TrelloLinkBanner text={t.trello.linkBannerMyTasks} />}
      <div className="chips" role="group" aria-label={t.tm.filterProject}>
        <Chip pressed={!showHidden && proj === "all"} onClick={() => { setShowHidden(false); setProj("all"); }}>{t.tm.allProjects}</Chip>
        {(q.data?.projects ?? []).map((p) => (
          <Chip key={p.project_id} pressed={!showHidden && proj === p.project_id} onClick={() => { setShowHidden(false); setProj(p.project_id); }}>{p.name}</Chip>
        ))}
        {hiddenCount > 0 && (
          <Chip pressed={showHidden} onClick={() => setShowHidden((v) => !v)}>{t.tm.hiddenTab(hiddenCount)}</Chip>
        )}
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} />
        : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : !all.length ? <section className="card empty"><Empty title={t.tm.empty}>{t.tm.emptySub}</Empty></section>
        : !items.length ? <section className="card empty"><Empty title={t.tm.allHidden}>{t.tm.allHiddenSub}</Empty></section>
        : (
          <section className="tm-wrap">
            {/* Figma "My Tasks / Default": one card per task; explicit roles keep it a table for screen readers */}
            <table className="tbl tm-list" role="table">
              <thead role="rowgroup"><tr role="row"><th role="columnheader">{t.cols.task}</th><th role="columnheader">{t.tm.colProject}</th><th role="columnheader">{t.cols.deadline}</th><th role="columnheader">{t.tm.colFlag}</th><th role="columnheader"><span className="sr-only">{t.v3.more}</span></th></tr></thead>
              <tbody role="rowgroup">
                {items.map((x) => (
                  <tr key={key(x)} role="row" className={x.flag ? "flagged" : ""}>
                    <td className="t" role="cell">
                      {x.title}
                      <small>
                        <Link className="link-btn" to={`/meetings/${x.meeting.meeting_id}?tab=tasks`}>{x.meeting.title || x.meeting.meeting_date}</Link>
                        {" · "}
                        {x.evidence.slice(0, 1).map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={x.meeting.meeting_id} ev={e} />)}
                      </small>
                    </td>
                    <td role="cell" className="tm-proj">{x.project ? <Link className="link-btn" to={`/projects/${x.project.project_id}`}>{x.project.name}</Link> : t.project.noProject}</td>
                    <td role="cell" className="tm-due"><DuePill deadline={x.deadline} /></td>
                    <td role="cell" className="tm-flag"><FlagCell task={x} /></td>
                    <td role="cell" className="tm-act">
                      <TrelloLink url={x.trello_url} title={x.title} />
                      <Button variant="soft" size="sm" onClick={() => toggleHide(x)}>{showHidden ? t.tm.unhide : t.tm.hide}</Button>
                      {!showHidden && (
                        <Actions task={x} onFlag={() => setFlagging(x)}
                                 onWithdraw={() => withdraw.mutate(x, { onSuccess: () => toast(t.tm.withdrawn), onError: (e) => toast(errorText(e)) })} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      {flagging && <FlagDialog task={flagging} onClose={() => setFlagging(null)} />}
    </>
  );
}
