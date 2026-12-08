import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMeeting } from "@/api/meetings";
import type { FlagReason, MyTask, TaskColumn, WorkStatus } from "@/api/types";
import { useFlagTask, useMyTasks, useUpdateMyTask, useWithdrawFlag } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { fmtAgo } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Badge, Button, Chip, Menu, DuePill, Empty, ErrorBox, Modal, Select, Spinner, type Tone, useToast } from "@/ui";
import { t } from "@/i18n";
import { DeadlineCalendar } from "./DeadlineCalendar";
import { errorText } from "@/api/errorText";

const COLS: TaskColumn[] = ["todo", "in_progress", "done", "flagged"];
const WORK: WorkStatus[] = ["todo", "in_progress", "done"];
const REASONS: FlagReason[] = ["not_my_task", "wrong_description", "wrong_deadline", "not_a_task", "blocked", "other"];
// One colour per status everywhere (board, pills, calendar): To do yellow, In progress blue, Done green, Flagged red.
const TONE: Record<string, Tone> = { todo: "todo", in_progress: "info", done: "success", flagged: "danger" };

/** To do / In progress / Done / Flagged, as a pill (read-only places: home, project and meeting task tables). */
export function WorkPill({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  return <Badge tone={TONE[status] ?? "neutral"}>{t.tm.cols[status] ?? status}</Badge>;
}

/** D17: names of the OTHER assignees who flagged this task (my own flag is `task.flag`); null when none. My own
 *  column and status stay mine: someone else's flag does not block me. */
export function othersFlagged(task: Pick<MyTask, "flag" | "flags">): string | null {
  const names = (task.flags ?? []).filter((f) => f.flag_id !== task.flag?.flag_id).map((f) => f.by?.display_name ?? "?");
  return names.length ? names.join(", ") : null;
}

const key = (x: MyTask) => `${x.meeting.meeting_id}/${x.task_id}`;
const byDeadline = (a: MyTask, b: MyTask) => (a.deadline ?? "9").localeCompare(b.deadline ?? "9");

type View = "board" | "list" | "calendar";
const VIEWS: View[] = ["board", "list", "calendar"];
const asView = (v: string | null): View | null => (VIEWS.includes(v as View) ? (v as View) : null);

function StatusSelect({ task, onChange }: { task: MyTask; onChange: (s: WorkStatus) => void }) {
  return (
    <Select
      className="mini-select"
      aria-label={t.tm.statusOf(task.title)}
      value={task.work_status ?? "todo"}
      onChange={(v) => onChange(v as WorkStatus)}
      options={WORK.map((s) => ({ value: s, label: t.tm.cols[s] }))}
    />
  );
}

/** List row actions (Figma 14): one ⋯ menu with Note / Flag / Open meeting; a flagged task keeps its Withdraw button. */
function Actions({ task, onNote, onFlag, onWithdraw }: { task: MyTask; onNote: () => void; onFlag: () => void; onWithdraw: () => void }) {
  const navigate = useNavigate();
  if (task.flag) return <Button variant="soft" size="sm" onClick={onWithdraw}>{t.tm.withdraw}</Button>;
  return (
    <Menu compact label={`${t.v3.more}: ${task.title}`} items={[
      { label: t.tm.note, onSelect: onNote },
      { label: t.tm.flag, danger: true, onSelect: onFlag },
      { label: t.tm.openMeeting, onSelect: () => navigate(`/meetings/${task.meeting.meeting_id}?tab=tasks`) },
    ]} />
  );
}

type Handlers = { setStatus: (x: MyTask, s: WorkStatus) => void; note: (x: MyTask) => void; flag: (x: MyTask) => void; withdraw: (x: MyTask) => void };

function Card({ task, h, onDragStart }: { task: MyTask; h: Handlers; onDragStart: (x: MyTask) => void }) {
  const flagged = !!task.flag;
  const [dragging, setDragging] = useState(false);
  return (
    <article
      className={`kcard ${flagged ? "flag" : ""} ${task.column === "done" ? "done" : ""} ${dragging ? "dragging" : ""}`}
      draggable={!flagged}
      onDragStart={(e) => { setDragging(true); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", key(task)); onDragStart(task); }}
      onDragEnd={() => setDragging(false)}
      data-testid="kcard"
    >
      {/* v3: status, note and flag moved from three buttons under the card into its ⋯ menu */}
      <span className="ktop">
        <span className="kt">{task.title}</span>
        {!flagged && (
          <Menu compact label={`${t.v3.more}: ${task.title}`} items={[
            ...WORK.filter((s) => s !== (task.work_status ?? "todo")).map((s) => ({ label: `→ ${t.tm.cols[s]}`, onSelect: () => h.setStatus(task, s) })),
            { label: t.tm.note, onSelect: () => h.note(task) },
            { label: t.tm.flag, danger: true, onSelect: () => h.flag(task) },
          ]} />
        )}
      </span>
      <span className="km">{task.project?.name ?? t.project.noProject} · {task.meeting.title || task.meeting.meeting_date}</span>
      {task.progress_note && !flagged && <span className="kn">{task.progress_note}</span>}
      {!task.flag && othersFlagged(task) && <span className="kn bad">{t.tm.otherFlagged(othersFlagged(task)!)}</span>}
      {task.flag && (
        <span className="kflag">
          {t.tm.reasons[task.flag.reason]}{task.flag.suggested ? ` · ${t.tm.suggested(task.flag.suggested.display_name)}` : ""} · {t.tm.waiting}
        </span>
      )}
      <span className="krow">
        <DuePill deadline={task.deadline} done={task.column === "done"} />
        {flagged
          ? <button type="button" className="link-btn" title={t.tm.sent(fmtAgo(task.flag!.created_at))} onClick={() => h.withdraw(task)}>{t.tm.withdraw}</button>
          : task.evidence.slice(0, 1).map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={task.meeting.meeting_id} ev={e} />)}
      </span>
    </article>
  );
}

function Board({ items, h }: { items: MyTask[]; h: Handlers }) {
  const [dragged, setDragged] = useState<MyTask | null>(null);
  const [over, setOver] = useState<TaskColumn | null>(null);
  const drop = (col: TaskColumn) => {
    setOver(null);
    const x = dragged;
    setDragged(null);
    if (!x || x.column === col) return;
    if (col === "flagged") h.flag(x);
    else h.setStatus(x, col);
  };
  return (
    <>
      <div className="board">
        {COLS.map((c) => {
          const list = items.filter((x) => x.column === c).sort(byDeadline);
          return (
            <section
              key={c}
              className={`kcol ${c} ${over === c ? "over" : ""}`}
              aria-label={t.tm.cols[c]}
              onDragOver={(e) => { if (dragged) { e.preventDefault(); setOver(c); } }}
              onDragLeave={() => setOver((o) => (o === c ? null : o))}
              onDrop={(e) => { e.preventDefault(); drop(c); }}
            >
              <div className="kcol-head"><span className="kch"><i className={`sdot d-${TONE[c] ?? "neutral"}`} aria-hidden="true" />{t.tm.cols[c]}</span><span>{list.length}</span></div>
              {list.length ? list.map((x) => <Card key={key(x)} task={x} h={h} onDragStart={setDragged} />)
                : <div className="kempty">{c === "flagged" ? t.tm.dropFlag : t.tm.noTasks}</div>}
            </section>
          );
        })}
      </div>
    </>
  );
}

function List({ items, h }: { items: MyTask[]; h: Handlers }) {
  return (
    <section className="card tbl-card" style={{ padding: "8px 12px" }}>
      <table className="tbl tm-list">
        <thead><tr><th>{t.cols.task}</th><th>{t.tm.colProject}</th><th>{t.cols.deadline}</th><th>{t.cols.status}</th><th /></tr></thead>
        <tbody>
          {[...items].sort(byDeadline).map((x) => (
            <tr key={key(x)} className={x.column === "done" ? "done" : ""}>
              <td className="t">
                {x.title}
                <small>
                  <Link className="link-btn" to={`/meetings/${x.meeting.meeting_id}?tab=tasks`}>{x.meeting.title || x.meeting.meeting_date}</Link>
                  {" · "}
                  {x.evidence.slice(0, 1).map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={x.meeting.meeting_id} ev={e} />)}
                </small>
              </td>
              <td>{x.project ? <Link className="link-btn" to={`/projects/${x.project.project_id}`}>{x.project.name}</Link> : t.project.noProject}</td>
              <td><DuePill deadline={x.deadline} done={x.column === "done"} /></td>
              <td>{x.flag ? <WorkPill status="flagged" /> : <StatusSelect task={x} onChange={(s) => h.setStatus(x, s)} />}</td>
              <td style={{ textAlign: "right" }}><Actions task={x} onNote={() => h.note(x)} onFlag={() => h.flag(x)} onWithdraw={() => h.withdraw(x)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function NoteDialog({ task, onClose }: { task: MyTask; onClose: () => void }) {
  const update = useUpdateMyTask();
  const toast = useToast();
  const [text, setText] = useState(task.progress_note ?? "");
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={t.tm.noteTitle} description={t.tm.noteSub}
      footer={<>
        <Button variant="outline" onClick={onClose}>{t.common.cancel}</Button>
        <Button busy={update.isPending} onClick={() => update.mutate({ task, patch: { progress_note: text.trim() || null } }, {
          onSuccess: () => { toast(t.tm.noteSaved); onClose(); },
          onError: (e) => toast(errorText(e)),
        })}>{t.tm.saveNote}</Button>
      </>}>
      <div className="task-name">{task.title}</div>
      <div className="field">
        <label className="field-label" htmlFor="nNote">{t.tm.noteLabel}</label>
        <textarea className="input" id="nNote" maxLength={500} placeholder={t.tm.notePh} value={text} onChange={(e) => setText(e.target.value)} />
      </div>
    </Modal>
  );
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

/** 14 · Task manager (v2): every task assigned to me, Board (To do / In progress / Done / Flagged) or List,
 *  filtered by project. Drag a card to change its status; dropping on Flagged opens the flag form for the host. */
export function TaskManagerPage() {
  const q = useMyTasks();
  const update = useUpdateMyTask();
  const withdraw = useWithdrawFlag();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  // The sidebar item and every Home link open the calendar; ?view=board|list opens another view.
  const [view, setView] = useState<View>(() => asView(params.get("view")) ?? "calendar");
  const [proj, setProj] = useState<number | "all">("all");
  const [noting, setNoting] = useState<MyTask | null>(null);
  const [flagging, setFlagging] = useState<MyTask | null>(null);
  const pickView = (v: View) => {
    setView(v);
    if (params.has("view")) setParams({}, { replace: true });
  };
  const fail = (e: unknown) => toast(errorText(e));
  const h: Handlers = {
    setStatus: (x, s) => x.work_status !== s && update.mutate({ task: x, patch: { work_status: s } }, {
      onSuccess: () => toast(s === "done" ? t.tm.doneToast : t.tm.moved(t.tm.cols[s])),
      onError: fail,
    }),
    note: setNoting,
    flag: setFlagging,
    withdraw: (x) => withdraw.mutate(x, { onSuccess: () => toast(t.tm.withdrawn), onError: fail }),
  };
  const all = q.data?.items ?? [];
  const items = all.filter((x) => proj === "all" || x.project?.project_id === proj);
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.tm.title}</h1>
        </div>
        <div className="segmented" role="group" aria-label={t.tm.view}>
          <button type="button" aria-pressed={view === "calendar"} onClick={() => pickView("calendar")}>{t.tm.calendar}</button>
          <button type="button" aria-pressed={view === "board"} onClick={() => pickView("board")}>{t.tm.board}</button>
          <button type="button" aria-pressed={view === "list"} onClick={() => pickView("list")}>{t.tm.list}</button>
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
        : view === "board" ? <Board items={items} h={h} />
        : view === "list" ? <List items={items} h={h} />
        : <DeadlineCalendar items={items} statusPill={(x) => <WorkPill status={x.column} />} />}
      {noting && <NoteDialog task={noting} onClose={() => setNoting(null)} />}
      {flagging && <FlagDialog task={flagging} onClose={() => setFlagging(null)} />}
    </>
  );
}
