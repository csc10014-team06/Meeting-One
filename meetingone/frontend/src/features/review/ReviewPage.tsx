import { useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "@/api/client";
import { useMeeting, useTranscript } from "@/api/meetings";
import { confirmBlockers, localBlockers, useConfirmMeeting, useTasks, useUpdateTask, type TaskPatch } from "@/api/tasks";
import type { Meeting, Task } from "@/api/types";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Banner, Button, Card, ErrorBox, Icon, Modal, Pill, Spinner, useToast } from "@/ui";
import { t } from "@/strings.vi";
import { MeetingHead } from "@/features/meetings/common";
import { useSpeakerName } from "@/features/meetings/DetailTabs";
import { reviewTone } from "@/features/meetings/TaskCard";
import { AddTaskDialog, TaskEditDialog } from "./TaskDialogs";

function Row({ m, task, speakerName, onEdit }: { m: Meeting; task: Task; speakerName: (s?: string | null) => string | null; onEdit: () => void }) {
  const update = useUpdateTask(m.meeting_id);
  const toast = useToast();
  const patch = (p: TaskPatch) => update.mutate({ taskId: task.task_id, patch: p }, {
    onError: (e) => toast(e instanceof ApiError ? e.message : t.common.networkError),
  });
  const rejected = task.status === "rejected";
  return (
    <div className="rv-row">
      <div>
        <div className="t" style={rejected ? { textDecoration: "line-through", color: "var(--ink-600)" } : undefined}>{task.title}</div>
        <div className="t-sub">
          <Pill tone={reviewTone[task.status]}>{t.tasks[task.status]}</Pill>
          {task.source === "manual" && <Pill tone="info">{t.tasks.manual}</Pill>}
          {task.evidence.map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={m.meeting_id} ev={e} speaker={speakerName(e.speaker_id)} />)}
          {task.confidence != null && <span className="hint">{t.tasks.confidence(Math.round(task.confidence * 100))}</span>}
        </div>
      </div>
      <select
        aria-label={`${t.review.assignee}: ${task.title}`}
        className={!task.assignee.user_id && !rejected ? "warn" : ""}
        value={task.assignee.user_id ?? ""}
        disabled={update.isPending}
        onChange={(e) => patch({ assignee: e.target.value ? { user_id: Number(e.target.value) } : null })}
      >
        <option value="">{task.assignee.display_name && !task.assignee.user_id ? `${task.assignee.display_name} (?)` : t.common.unassigned}</option>
        {m.participants.map((p) => <option key={p.user_id} value={p.user_id}>{p.display_name}</option>)}
      </select>
      <input
        type="datetime-local"
        aria-label={`${t.review.deadline}: ${task.title}`}
        defaultValue={task.deadline ?? ""}
        key={task.deadline ?? "none"}
        title={task.deadline_text ?? undefined}
        onBlur={(e) => (e.target.value || null) !== task.deadline && patch({ deadline: e.target.value || null })}
      />
      <div className="acts">
        <button type="button" className="icon-btn" title={t.review.edit} aria-label={`${t.review.edit}: ${task.title}`} onClick={onEdit}><Icon name="edit" size={14} /></button>
        {task.status === "draft" ? (
          <>
            <Button size="sm" variant="outline" onClick={() => patch({ status: "rejected" })} disabled={update.isPending}>{t.review.reject}</Button>
            <Button size="sm" onClick={() => patch({ status: "approved" })} disabled={update.isPending}>{t.review.approve}</Button>
          </>
        ) : (
          <Button size="sm" variant="soft" onClick={() => patch({ status: "draft" })} disabled={update.isPending}>{t.review.undo}</Button>
        )}
      </div>
      {!task.assignee.user_id && !rejected && <div className="ai-hint"><Icon name="warn" size={14} /> {t.review.hint}</div>}
    </div>
  );
}

/** 16 · Host review & confirm (checkpoint 2). */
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

  if (meeting.isError) return <Navigate to="/" replace />;
  if (!meeting.data) return <Spinner label={t.common.loading} />;
  const m = meeting.data;
  if (m.status !== "done" || m.review_state === "confirmed" || m.my_role !== "host") return <Navigate to={`/meetings/${id}`} replace />;
  if (tasks.isLoading) return <Spinner label={t.common.loading} />;
  if (tasks.isError) return <ErrorBox error={tasks.error} onRetry={() => tasks.refetch()} />;

  const list = tasks.data?.tasks ?? [];
  const handled = list.filter((x) => x.status !== "draft").length;
  const approved = list.filter((x) => x.status === "approved").length;
  const local = localBlockers(list);
  const server = confirm.error instanceof ApiError && confirm.error.status === 409 ? confirmBlockers(confirm.error.details) : null;
  const block = server ?? local;
  const title = (tid: string) => list.find((x) => x.task_id === tid)?.title ?? tid;

  return (
    <>
      <MeetingHead m={m} right={<Link className="btn btn-outline" to={`/meetings/${id}`}>{t.meeting.tabs.transcript}</Link>} />
      <div className="review-head">
        <div>
          <h2 className="page-title" style={{ fontSize: 22 }}>{t.review.title}</h2>
          <p>{t.review.sub}</p>
        </div>
        <Button variant="outline" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {t.review.add}</Button>
      </div>
      <div className="review-grid">
        <Card className="panel">
          <div className="rv-head"><span>{t.review.titleLabel}</span><span>{t.review.assignee}</span><span>{t.review.deadline}</span><span /></div>
          {list.length ? list.map((x) => <Row key={x.task_id} m={m} task={x} speakerName={speakerName} onEdit={() => setEditing(x)} />)
            : <p className="empty">{t.tasks.none}</p>}
        </Card>
        <Card className="panel">
          <div className="prog-big"><b>{handled}/{list.length}</b><span>{t.review.progress(handled, list.length)}</span></div>
          <div className="bar"><i style={{ width: `${list.length ? (handled / list.length) * 100 : 0}%` }} /></div>
          {block.drafts.length > 0 && <Banner kind="warn">{t.review.blockedDraft(block.drafts.length)}</Banner>}
          {block.unassigned.length > 0 && (
            <div className="wait-box">
              <b>{t.review.blockedUnassigned(block.unassigned.length)}</b>
              <ol>{block.unassigned.map((tid) => <li key={tid}>{title(tid)}</li>)}</ol>
            </div>
          )}
          <Button className="wide" disabled={!list.length} onClick={() => { confirm.reset(); setConfirmOpen(true); }}>
            <Icon name="check" size={14} /> {t.review.confirm}
          </Button>
        </Card>
      </div>

      {editing && <TaskEditDialog m={m} task={editing} onClose={() => setEditing(null)} />}
      {adding && transcript.data && <AddTaskDialog m={m} transcript={transcript.data} onClose={() => setAdding(false)} />}
      <Modal
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={t.review.confirmTitle}
        description={t.review.confirmText(approved)}
        footer={<>
          <Button variant="outline" onClick={() => setConfirmOpen(false)}>{t.common.cancel}</Button>
          <Button busy={confirm.isPending} disabled={local.drafts.length > 0 || local.unassigned.length > 0}
                  onClick={() => confirm.mutate(undefined, { onSuccess: () => { setConfirmOpen(false); toast(t.review.confirmed); nav(`/meetings/${id}?tab=summary`); } })}>
            {t.review.confirm}
          </Button>
        </>}
      >
        {(local.drafts.length > 0 || local.unassigned.length > 0) && (
          <div className="flex flex-col gap-2">
            {local.drafts.length > 0 && <Banner kind="warn">{t.review.blockedDraft(local.drafts.length)}</Banner>}
            {local.unassigned.length > 0 && <Banner kind="warn">{t.review.blockedUnassigned(local.unassigned.length)}</Banner>}
          </div>
        )}
        {confirm.error && !(confirm.error instanceof ApiError && confirm.error.status === 409) && <ErrorBox error={confirm.error} />}
      </Modal>
    </>
  );
}
