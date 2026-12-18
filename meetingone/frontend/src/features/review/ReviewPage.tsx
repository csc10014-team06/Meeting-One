import { useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "@/api/client";
import { useMeeting, useTranscript } from "@/api/meetings";
import { confirmBlockers, localBlockers, useConfirmMeeting, useSummary, useTasks, useUpdateTask, type TaskPatch } from "@/api/tasks";
import type { Meeting, Task } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { usePlayer } from "@/player/PlayerProvider";
import { Banner, Button, Card, ErrorBox, Icon, Modal, Pill, PlayIcon, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { MeetingHead } from "@/features/meetings/common";
import { useSpeakerName } from "@/features/meetings/DetailTabs";
import { AddTaskDialog, AssigneePicker, TaskEditDialog, assigneesPayload, needsPerson, personOptions, pickedFromRows } from "./TaskDialogs";
import { errorText } from "@/api/errorText";

/** Below this the row shows "Low confidence". Display only (rule 2): it never approves, assigns or hides anything. */
const LOW_CONFIDENCE = 0.6;

function Row({ m, task, speakerName, onEdit }: { m: Meeting; task: Task; speakerName: (s?: string | null) => string | null; onEdit: () => void }) {
  const update = useUpdateTask(m.meeting_id);
  const { playSegment, state } = usePlayer();
  const toast = useToast();
  const patch = (p: TaskPatch) => update.mutate({ taskId: task.task_id, patch: p }, {
    onError: (e) => toast(errorText(e)),
  });
  const removed = task.status === "rejected";
  const picked = pickedFromRows(task.assignees);
  const low = !removed && task.confidence != null && task.confidence < LOW_CONFIDENCE;
  const ev = task.evidence[0];
  const playingEv = !!ev && state.clip?.meetingId === m.meeting_id && state.clip.segmentId === ev.segment_id && state.playing;
  return (
    <article className={`rv-card ${removed ? "removed" : ""}`}>
      <div className="rv-top">
        <span className="pill p-neutral">{removed ? t.fig.removedShort : t.fig.draft}</span>
        <span className="rv-title">{task.title}</span>
        {task.source === "manual" && <Pill tone="info">{t.tasks.manual}</Pill>}
        {low && <span className="rv-low" title={t.review.lowConfidence}>{t.v3.aiCheck(Math.round((task.confidence ?? 0) * 100))}</span>}
        <div className="rv-acts">
          {removed
            ? <Button variant="soft" size="sm" onClick={() => patch({ status: "draft" })} disabled={update.isPending}><Icon name="undo" size={14} /> {t.review.undo}</Button>
            : <>
                <Button variant="soft" size="sm" onClick={onEdit}><Icon name="edit" size={14} /> {t.review.edit}</Button>
                <Button variant="soft" size="sm" disabled={update.isPending} onClick={() => patch({ status: "rejected" })}
                        aria-label={`${t.review.remove}: ${task.title}`}>{t.review.remove}</Button>
              </>}
        </div>
      </div>
      <div className="rv-meta">
        {/* several people (D17): each change replaces the task's list at once */}
        <AssigneePicker
          compact
          label={`${t.review.assignee}: ${task.title}`}
          value={picked}
          disabled={update.isPending || removed}
          warn={!removed && needsPerson(picked)}
          onChange={(next) => patch({ assignees: assigneesPayload(next) })}
          options={personOptions(m)}
        />
        <label className="rv-due" title={task.deadline_text ? t.fig.said(task.deadline_text) : undefined}>
          <Icon name="calendar" size={14} />
          <input
            type="datetime-local"
            aria-label={`${t.review.deadline}: ${task.title}`}
            defaultValue={task.deadline ?? ""}
            key={task.deadline ?? "none"}
            disabled={removed}
            title={task.deadline_text ? t.fig.said(task.deadline_text) : undefined}
            onBlur={(e) => (e.target.value || null) !== task.deadline && patch({ deadline: e.target.value || null })}
          />
        </label>
        {ev && (
          <button
            type="button"
            className={`ev-chip ${playingEv ? "active" : ""}`}
            aria-pressed={playingEv}
            title={ev.quote ? `${t.tasks.playEvidence}: “${ev.quote}”` : t.tasks.playEvidence}
            onClick={() => playSegment({ meetingId: m.meeting_id, segmentId: ev.segment_id, startMs: ev.start_ms ?? 0, endMs: ev.end_ms, speaker: speakerName(ev.speaker_id), quote: ev.quote })}
          >
            <PlayIcon size={8} color="currentColor" /> <strong>{fmtClock(ev.start_ms ?? 0)}</strong>
          </button>
        )}
      </div>
    </article>
  );
}

/** v3: the minutes collapse into one bar ("Minutes (n key points) · first points…  Show minutes ▾"). */
function SummaryBar({ meetingId }: { meetingId: string }) {
  const summary = useSummary(meetingId);
  const [open, setOpen] = useState(false);
  const points = (summary.data ?? "").split(/(?<=\.)\s+/).map((p) => p.trim()).filter(Boolean);
  if (!points.length) return null;
  return (
    <div>
      <button type="button" className="sum-bar" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="l"><b>{t.v3.summaryBar(points.length)}</b>{!open && <span>· {points.join(" ")}</span>}</span>
        <span className="r">{open ? t.v3.hideSummary : t.v3.showSummary} <Icon name={open ? "chevron-up" : "chevron-down"} size={14} /></span>
      </button>
      {open && <Card className="panel" style={{ marginTop: 8 }}><ul className="sum-list">{points.map((p, i) => <li key={i}>{p}</li>)}</ul></Card>}
    </div>
  );
}

/** 16 · Host review & confirm (checkpoint 2 of 2, v2): keep or remove each AI draft, fix owner and deadline, add what
 *  the AI missed, then confirm once. Confirming approves the kept drafts (D13); nothing reaches anyone before that. */
export function ReviewPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const meeting = useMeeting(id);
  const tasks = useTasks(id, meeting.data?.status === "done");
  const transcript = useTranscript(id, meeting.data?.status === "done");
  const confirm = useConfirmMeeting(id);
  const speakerName = useSpeakerName(transcript.data);
  const [editing, setEditing] = useState<Task | null>(null);
  const [adding, setAdding] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  if (meeting.isError) {
    if (meeting.error instanceof ApiError && meeting.error.status === 404) return <Navigate to="/" replace />;
    return <ErrorBox error={meeting.error} onRetry={() => meeting.refetch()} />;
  }
  if (!meeting.data) return <Spinner label={t.common.loading} />;
  const m = meeting.data;
  if (m.status !== "done" || m.review_state === "confirmed" || m.my_role !== "host") return <Navigate to={`/meetings/${id}`} replace />;
  if (tasks.isLoading) return <Spinner label={t.common.loading} />;
  if (tasks.isError) return <ErrorBox error={tasks.error} onRetry={() => tasks.refetch()} />;

  const list = tasks.data?.tasks ?? [];
  const kept = list.filter((x) => x.status !== "rejected").length;
  const local = localBlockers(list);
  const server = confirm.error instanceof ApiError && confirm.error.status === 409 ? confirmBlockers(confirm.error.details) : null;
  const unassigned = (server ?? local).unassigned;
  const title = (tid: string) => list.find((x) => x.task_id === tid)?.title ?? tid;
  // POST /confirm only refuses kept tasks without a person; a meeting with no kept task can be closed too
  const ready = local.unassigned.length === 0;
  const sendLabel = kept ? t.review.confirmSend(kept) : t.review.confirmNone;

  return (
    <>
      <MeetingHead m={m} step={3} heading={t.review.title} lead={t.review.lead} right={<>
        {m.project && <span className="meta-chip">{m.project.name} · {t.meeting.participants(m.participants.length)}</span>}
        <Button variant="outline" size="sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {t.review.addShort}</Button>
      </>} />
      <SummaryBar meetingId={id} />
      <div className="rv-panel-head">
        <h2>{t.review.found} <span className="count">{list.length}</span></h2>
      </div>
      <div className="rv-list">
        {list.length ? list.map((x) => <Row key={x.task_id} m={m} task={x} speakerName={speakerName} onEdit={() => setEditing(x)} />)
          : <p className="empty">{t.tasks.none}</p>}
      </div>

      {!m.project && kept > 0 && <Banner kind="warn">{t.trello.noProjectWarn}</Banner>}
      <div className={`confirm-bar sticky-bar ${ready ? "ok" : "blocked"}`}>
        <span className="msg" title={unassigned.length ? t.review.barUnassigned(unassigned.length) : kept ? t.review.barReady(kept) : t.review.barNothing}>
          <i className={`sdot d-${unassigned.length ? "warning" : "success"}`} aria-hidden="true" />
          {unassigned.length ? t.v3.left(unassigned.length) : kept ? t.v3.allSet : t.review.barNothing}
          {list.length > 0 && <span style={{ fontWeight: 400, color: "var(--ink-600)" }}>· {t.v3.kept(kept, list.length)}</span>}
        </span>
        <Button disabled={!ready} onClick={() => { confirm.reset(); setConfirmOpen(true); }}>
          {sendLabel}
        </Button>
      </div>

      {editing && <TaskEditDialog m={m} task={editing} onClose={() => setEditing(null)} />}
      {adding && transcript.data && <AddTaskDialog m={m} transcript={transcript.data} onClose={() => setAdding(false)} />}
      <Modal
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={t.review.confirmTitle}
        description={kept ? (m.project ? t.trello.confirmTrello(kept, m.project.name) : t.review.confirmText(kept)) : t.review.confirmTextNone}
        footer={<>
          <Button variant="outline" onClick={() => setConfirmOpen(false)}>{t.common.cancel}</Button>
          <Button busy={confirm.isPending} disabled={!ready}
                  onClick={() => confirm.mutate(undefined, { onSuccess: () => { setConfirmOpen(false); toast(t.review.confirmed); nav(`/meetings/${id}?tab=summary`); } })}>
            {sendLabel}
          </Button>
        </>}
      >
        {unassigned.length > 0 && (
          <div className="wait-box">
            <b>{t.review.blockedUnassigned(unassigned.length)}</b>
            <ol>{unassigned.map((tid) => <li key={tid}>{title(tid)}</li>)}</ol>
          </div>
        )}
        {confirm.error && !(server && (server.unassigned.length || server.drafts.length)) && <ErrorBox error={confirm.error} />}
      </Modal>
      {!list.length && <Banner kind="info">{t.tasks.none}</Banner>}
    </>
  );
}
