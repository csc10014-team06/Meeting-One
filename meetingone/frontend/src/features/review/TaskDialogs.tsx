import { useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ApiError } from "@/api/client";
import { useCreateTask, useUpdateTask } from "@/api/tasks";
import type { Meeting, Task, Transcript } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { Button, Field, Input, Modal, Select, useToast } from "@/ui";
import { t } from "@/strings.vi";

export const participantOptions = (m: Meeting) => m.participants.map((p) => ({ value: String(p.user_id), label: p.display_name }));

function errText(e: unknown) {
  return e instanceof ApiError ? e.message : e ? t.common.networkError : null;
}

// Same limits as the backend (TaskPatch / TaskCreate). A deadline is a local date AND time, YYYY-MM-DDTHH:MM (D10).
const title = z.string().trim().min(1, t.review.errTitle).max(300, t.review.errTitle);
const deadline = z.string().regex(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})?$/, t.review.errDeadline);
const assignee = z.string(); // "" = nobody yet, else a participant's user_id

export const editSchema = z.object({ title, deadline, deadline_text: z.string().trim().max(300), assignee });
export const addSchema = z.object({
  title, deadline, assignee,
  evidence: z.array(z.string()).min(1, t.review.errEvidence).max(5, t.review.errEvidence),
});
type EditForm = z.infer<typeof editSchema>;
type AddForm = z.infer<typeof addSchema>;

/** Edit title / deadline / original deadline words / assignee of one task (evidence and confidence are read-only). */
export function TaskEditDialog({ m, task, onClose }: { m: Meeting; task: Task; onClose: () => void }) {
  const update = useUpdateTask(m.meeting_id);
  const toast = useToast();
  const before = task.assignee.user_id ? String(task.assignee.user_id) : "";
  const { register, control, handleSubmit, formState: { errors } } = useForm<EditForm>({
    resolver: zodResolver(editSchema),
    defaultValues: { title: task.title, deadline: task.deadline ?? "", deadline_text: task.deadline_text ?? "", assignee: before },
  });
  const save = handleSubmit((v) => update.mutate({
    taskId: task.task_id,
    patch: {
      title: v.title,
      deadline: v.deadline || null,
      deadline_text: v.deadline_text || null,
      ...(v.assignee !== before ? { assignee: v.assignee ? { user_id: Number(v.assignee) } : null } : {}),
    },
  }, { onSuccess: () => { toast(t.review.saved); onClose(); } }));
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={t.review.edit} description={task.task_id}
           footer={<><Button variant="outline" onClick={onClose}>{t.common.cancel}</Button><Button type="submit" form="taskEdit" busy={update.isPending}>{t.common.save}</Button></>}>
      <form id="taskEdit" className="flex flex-col gap-4" noValidate onSubmit={save}>
        <Field label={t.review.titleLabel} htmlFor="edTitle" error={errors.title?.message}>
          <Input id="edTitle" autoFocus {...register("title")} />
        </Field>
        <Field label={t.review.assignee} htmlFor="edWho">
          <Controller control={control} name="assignee" render={({ field }) => (
            <Select id="edWho" className="select" value={field.value} onChange={field.onChange}
                    emptyLabel={t.common.unassigned} options={participantOptions(m)} />
          )} />
        </Field>
        <div className="grid2">
          <Field label={t.review.deadline} htmlFor="edDl" error={errors.deadline?.message}>
            <Input id="edDl" type="datetime-local" {...register("deadline")} />
          </Field>
          <Field label={t.review.deadlineText} htmlFor="edDt" error={errors.deadline_text?.message}>
            <Input id="edDt" {...register("deadline_text")} />
          </Field>
        </div>
        {errText(update.error) && <p className="err-text" role="alert">{errText(update.error)}</p>}
      </form>
    </Modal>
  );
}

/** A task the AI missed: at least one transcript line as evidence (rule 5). */
export function AddTaskDialog({ m, transcript, onClose }: { m: Meeting; transcript: Transcript; onClose: () => void }) {
  const create = useCreateTask(m.meeting_id);
  const toast = useToast();
  const [q, setQ] = useState("");
  const { register, control, handleSubmit, watch, formState: { errors } } = useForm<AddForm>({
    resolver: zodResolver(addSchema),
    defaultValues: { title: "", deadline: "", assignee: "", evidence: [] },
  });
  const picked = watch("evidence");
  const names = useMemo(() => Object.fromEntries(transcript.speakers.map((s, i) => [s.speaker_id, s.display_name ?? `Người nói ${i + 1}`])), [transcript]);
  const segs = transcript.segments.filter((g) => !q || g.text.toLowerCase().includes(q.toLowerCase()));
  const save = handleSubmit((v) => create.mutate({
    title: v.title, assignee_user_id: v.assignee ? Number(v.assignee) : null, deadline: v.deadline || null, deadline_text: null,
    evidence: v.evidence.map((segment_id) => ({ segment_id })),
  }, { onSuccess: () => { toast(t.review.saved); onClose(); } }));
  return (
    <Modal open wide onOpenChange={(o) => !o && onClose()} title={t.review.add} description={t.review.addSub}
           footer={<><Button variant="outline" onClick={onClose}>{t.common.cancel}</Button><Button type="submit" form="taskAdd" busy={create.isPending}>{t.common.save}</Button></>}>
      <form id="taskAdd" className="flex flex-col gap-4" noValidate onSubmit={save}>
        <Field label={t.review.titleLabel} htmlFor="adTitle" error={errors.title?.message}>
          <Input id="adTitle" autoFocus {...register("title")} />
        </Field>
        <div className="grid2">
          <Field label={t.review.assignee} htmlFor="adWho">
            <Controller control={control} name="assignee" render={({ field }) => (
              <Select id="adWho" className="select" value={field.value} onChange={field.onChange}
                      emptyLabel={t.common.unassigned} options={participantOptions(m)} />
            )} />
          </Field>
          <Field label={t.review.deadline} htmlFor="adDl" error={errors.deadline?.message}>
            <Input id="adDl" type="datetime-local" {...register("deadline")} />
          </Field>
        </div>
        <Field label={`${t.review.pickEvidence} (${picked.length})`} htmlFor="adQ" error={errors.evidence?.message}>
          <Input id="adQ" placeholder={t.meeting.transcriptSearch} value={q} onChange={(e) => setQ(e.target.value)} />
        </Field>
        <Controller control={control} name="evidence" render={({ field }) => (
          <div className="people-results" style={{ maxHeight: 260, overflow: "auto" }}>
            {segs.map((g) => {
              const on = field.value.includes(g.segment_id);
              const toggle = () => field.onChange(on ? field.value.filter((x) => x !== g.segment_id)
                : field.value.length >= 5 ? field.value : [...field.value, g.segment_id]);
              return (
                <label key={g.segment_id} className="flex gap-3 items-start" style={{ padding: "10px 14px", borderTop: "1px solid var(--border-subtle)", cursor: "pointer" }}>
                  <input type="checkbox" checked={on} onChange={toggle} />
                  <span><b>{names[g.speaker_id]}</b> <span className="mono hint">{fmtClock(g.start_ms)}</span><br />{g.text}</span>
                </label>
              );
            })}
          </div>
        )} />
        {errText(create.error) && <p className="err-text" role="alert">{errText(create.error)}</p>}
      </form>
    </Modal>
  );
}
