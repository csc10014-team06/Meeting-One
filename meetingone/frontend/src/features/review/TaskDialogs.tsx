import { useMemo, useState } from "react";
import { ApiError } from "@/api/client";
import { useCreateTask, useUpdateTask } from "@/api/tasks";
import type { Meeting, Task, Transcript } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { Button, Field, Input, Modal, useToast } from "@/ui";
import { t } from "@/strings.vi";

function errText(e: unknown) {
  return e instanceof ApiError ? e.message : e ? t.common.networkError : null;
}

/** Edit title / deadline / original deadline words / assignee of one task (evidence and confidence are read-only). */
export function TaskEditDialog({ m, task, onClose }: { m: Meeting; task: Task; onClose: () => void }) {
  const update = useUpdateTask(m.meeting_id);
  const toast = useToast();
  const [title, setTitle] = useState(task.title);
  const [deadline, setDeadline] = useState(task.deadline ?? "");
  const [deadlineText, setDeadlineText] = useState(task.deadline_text ?? "");
  const [assignee, setAssignee] = useState<string>(task.assignee.user_id ? String(task.assignee.user_id) : "");
  const save = () => update.mutate({
    taskId: task.task_id,
    patch: {
      title: title.trim(),
      deadline: deadline || null,
      deadline_text: deadlineText.trim() || null,
      ...(String(task.assignee.user_id ?? "") !== assignee ? { assignee: assignee ? { user_id: Number(assignee) } : null } : {}),
    },
  }, { onSuccess: () => { toast(t.review.saved); onClose(); } });
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={t.review.edit} description={task.task_id}
           footer={<><Button variant="outline" onClick={onClose}>{t.common.cancel}</Button><Button busy={update.isPending} disabled={!title.trim()} onClick={save}>{t.common.save}</Button></>}>
      <Field label={t.review.titleLabel} htmlFor="edTitle"><Input id="edTitle" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field label={t.review.assignee} htmlFor="edWho">
        <select id="edWho" className="select" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
          <option value="">{t.common.unassigned}</option>
          {m.participants.map((p) => <option key={p.user_id} value={p.user_id}>{p.display_name}</option>)}
        </select>
      </Field>
      <div className="grid2">
        <Field label={t.review.deadline} htmlFor="edDl"><Input id="edDl" type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></Field>
        <Field label={t.review.deadlineText} htmlFor="edDt"><Input id="edDt" value={deadlineText} onChange={(e) => setDeadlineText(e.target.value)} /></Field>
      </div>
      {errText(update.error) && <p className="err-text" role="alert">{errText(update.error)}</p>}
    </Modal>
  );
}

/** A task the AI missed: at least one transcript line as evidence (rule 5). */
export function AddTaskDialog({ m, transcript, onClose }: { m: Meeting; transcript: Transcript; onClose: () => void }) {
  const create = useCreateTask(m.meeting_id);
  const toast = useToast();
  const [title, setTitle] = useState("");
  const [assignee, setAssignee] = useState("");
  const [deadline, setDeadline] = useState("");
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const names = useMemo(() => Object.fromEntries(transcript.speakers.map((s, i) => [s.speaker_id, s.display_name ?? `Người nói ${i + 1}`])), [transcript]);
  const segs = transcript.segments.filter((g) => !q || g.text.toLowerCase().includes(q.toLowerCase()));
  const toggle = (sid: string) => setPicked((p) => (p.includes(sid) ? p.filter((x) => x !== sid) : p.length >= 5 ? p : [...p, sid]));
  const save = () => create.mutate({
    title: title.trim(), assignee_user_id: assignee ? Number(assignee) : null, deadline: deadline || null, deadline_text: null,
    evidence: picked.map((segment_id) => ({ segment_id })),
  }, { onSuccess: () => { toast(t.review.saved); onClose(); } });
  return (
    <Modal open wide onOpenChange={(o) => !o && onClose()} title={t.review.add} description={t.review.addSub}
           footer={<><Button variant="outline" onClick={onClose}>{t.common.cancel}</Button><Button busy={create.isPending} disabled={!title.trim() || !picked.length} onClick={save}>{t.common.save}</Button></>}>
      <Field label={t.review.titleLabel} htmlFor="adTitle"><Input id="adTitle" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <div className="grid2">
        <Field label={t.review.assignee} htmlFor="adWho">
          <select id="adWho" className="select" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">{t.common.unassigned}</option>
            {m.participants.map((p) => <option key={p.user_id} value={p.user_id}>{p.display_name}</option>)}
          </select>
        </Field>
        <Field label={t.review.deadline} htmlFor="adDl"><Input id="adDl" type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} /></Field>
      </div>
      <Field label={`${t.review.pickEvidence} (${picked.length})`} htmlFor="adQ">
        <Input id="adQ" placeholder={t.meeting.transcriptSearch} value={q} onChange={(e) => setQ(e.target.value)} />
      </Field>
      <div className="people-results" style={{ maxHeight: 260, overflow: "auto" }}>
        {segs.map((g) => (
          <label key={g.segment_id} className="flex gap-3 items-start" style={{ padding: "10px 14px", borderTop: "1px solid var(--border-subtle)", cursor: "pointer" }}>
            <input type="checkbox" checked={picked.includes(g.segment_id)} onChange={() => toggle(g.segment_id)} />
            <span><b>{names[g.speaker_id]}</b> <span className="mono hint">{fmtClock(g.start_ms)}</span><br />{g.text}</span>
          </label>
        ))}
      </div>
      {errText(create.error) && <p className="err-text" role="alert">{errText(create.error)}</p>}
    </Modal>
  );
}
