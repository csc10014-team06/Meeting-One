import { useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { ApiError } from "@/api/client";
import { useMeeting, useTranscript } from "@/api/meetings";
import { confirmBlockers, localBlockers, useConfirmMeeting, useSummary, useTasks, useUpdateTask, type TaskPatch } from "@/api/tasks";
import type { Meeting, Task } from "@/api/types";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Banner, Button, Card, ErrorBox, Icon, Modal, Pill, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { MeetingHead } from "@/features/meetings/common";
import { useSpeakerName } from "@/features/meetings/DetailTabs";
import { AddTaskDialog, AssigneePicker, TaskEditDialog, assigneesPayload, needsPerson, personOptions, pickedFromRows } from "./TaskDialogs";
import { errorText } from "@/api/errorText";

/** Below this the row shows "Low confidence". Display only (rule 2): it never approves, assigns or hides anything. */
const LOW_CONFIDENCE = 0.6;

function Row({ m, task, speakerName, onEdit }: { m: Meeting; task: Task; speakerName: (s?: string | null) => string | null; onEdit: () => void }) {
  const update = useUpdateTask(m.meeting_id);
  const toast = useToast();
  const patch = (p: TaskPatch) => update.mutate({ taskId: task.task_id, patch: p }, {
    onError: (e) => toast(errorText(e)),
  });
  const removed = task.status === "rejected";
  const picked = pickedFromRows(task.assignees);
  return (
    <div className={`rv-row ${removed ? "removed" : ""}`}>
      <div>
        <div className="t">{task.title}</div>
        <div className="t-sub">
          {task.evidence.map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={m.meeting_id} ev={e} speaker={speakerName(e.speaker_id)} />)}
          {removed && <Pill>{t.review.removed}</Pill>}
          {task.source === "manual" && <Pill tone="info">{t.tasks.manual}</Pill>}
          {!removed && task.confidence != null && task.confidence < LOW_CONFIDENCE && <Pill tone="warning">{t.review.lowConfidence}</Pill>}
          {task.deadline_text && <span className="hint">“{task.deadline_text}”</span>}
        </div>
      </div>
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
      <input
        type="datetime-local"
        aria-label={`${t.review.deadline}: ${task.title}`}
        defaultValue={task.deadline ?? ""}
        key={task.deadline ?? "none"}
        disabled={removed}
        title={task.deadline_text ?? undefined}
        onBlur={(e) => (e.target.value || null) !== task.deadline && patch({ deadline: e.target.value || null })}
      />
      <div className="acts">
        <Button size="sm" variant="soft" onClick={onEdit} disabled={removed}>{t.common.edit}</Button>
        {removed
          ? <Button size="sm" variant="outline" onClick={() => patch({ status: "draft" })} disabled={update.isPending}>{t.review.keep}</Button>
          : <Button size="sm" variant="soft" onClick={() => patch({ status: "rejected" })} disabled={update.isPending}>{t.review.remove}</Button>}
      </div>
    </div>
  );
}

function SummaryCard({ meetingId }: { meetingId: string }) {
  const summary = useSummary(meetingId);
  const points = (summary.data ?? "").split(/(?<=\.)\s+/).map((p) => p.trim()).filter(Boolean);
  if (!points.length) return null;
  return (
    <Card className="panel">
      <h2>{t.meeting.tabs.summary}</h2>
      <ul className="sum-list">{points.map((p, i) => <li key={i}>{p}</li>)}</ul>
    </Card>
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
      <MeetingHead m={m} heading={t.review.title} lead={t.review.lead} />
      <SummaryCard meetingId={id} />
      <Card className="panel">
        <div className="panel-head">
          <h2>{t.review.found} <span className="count">{list.length}</span></h2>
          <Button variant="outline" size="sm" onClick={() => setAdding(true)}><Icon name="plus" size={14} /> {t.review.addShort}</Button>
        </div>
        <div className="rv-head"><span>{t.cols.task}</span><span>{t.cols.assignee}</span><span>{t.cols.deadline}</span><span /></div>
        {list.length ? list.map((x) => <Row key={x.task_id} m={m} task={x} speakerName={speakerName} onEdit={() => setEditing(x)} />)
          : <p className="empty">{t.tasks.none}</p>}
      </Card>

      <div className={`confirm-bar sticky-bar ${ready ? "ok" : ""}`}>
        <span>{unassigned.length ? t.review.barUnassigned(unassigned.length) : kept ? t.review.barReady(kept) : t.review.barNothing}</span>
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
        description={kept ? t.review.confirmText(kept) : t.review.confirmTextNone}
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
