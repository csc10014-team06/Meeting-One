import { useMemo, useState, type ReactNode } from "react";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ApiError } from "@/api/client";
import { type Person, useCreateTask, useUpdateTask } from "@/api/tasks";
import type { Meeting, Task, TaskAssignee, Transcript } from "@/api/types";
import { useSelfName } from "@/app/AuthProvider";
import { fmtClock } from "@/lib/time";
import { Button, Field, Icon, Input, Modal, Select, useToast } from "@/ui";
import { t } from "@/i18n";

// One picker value for "a participant or a guest" (D16): "u:<user_id>" / "g:<guest_id>", "" = nobody.
export type { Person };

/** Participants, then guests tagged "Guest". */
export const personOptions = (m: Pick<Meeting, "participants" | "guests">) => [
  ...m.participants.map((p) => ({ value: `u:${p.user_id}`, label: p.display_name, text: p.display_name })),
  ...(m.guests ?? []).map((g) => ({ value: `g:${g.guest_id}`, label: `${g.display_name} · ${t.guests.tag}`, text: g.display_name })),
];

/** The picker value of an assignee or speaker ("" when neither a user nor a guest). */
export const personValue = (x: { user_id?: number | null; guest_id?: number | null }) =>
  x.user_id ? `u:${x.user_id}` : x.guest_id ? `g:${x.guest_id}` : "";

/** Inverse of personValue: null for "" or anything that is not u:<n> / g:<n>. */
export function parsePerson(v: string): Person | null {
  const r = /^([ug]):(\d+)$/.exec(v);
  if (!r) return null;
  return r[1] === "u" ? { user_id: Number(r[2]) } : { guest_id: Number(r[2]) };
}

// ---- several assignees per task (D17) ------------------------------------------------------------------------------
/** Same cap as the backend (422 above it). */
export const MAX_ASSIGNEES = 30;
/** One chip: `value` is personValue() ("u:3" / "g:7"), or "" for a name the AI heard that matches nobody yet. */
export type Picked = { value: string; name: string };
type PersonOption = { value: string; text?: string; label: ReactNode };

/** The chips of a task as the server sends them (unresolved AI names keep their place, value ""). */
export const pickedFromRows = (rows: Pick<TaskAssignee, "user_id" | "guest_id" | "display_name">[]): Picked[] =>
  rows.map((r) => ({ value: personValue(r), name: r.display_name ?? "" }));

/** Add one participant / guest; a duplicate, junk value or a full list leaves the list as it is. */
export function addPicked(list: Picked[], value: string, options: PersonOption[]): Picked[] {
  const o = options.find((x) => x.value === value);
  if (!o || !parsePerson(value) || list.some((p) => p.value === value) || list.length >= MAX_ASSIGNEES) return list;
  return [...list, { value, name: o.text ?? String(o.label) }];
}

/** "Mọi người": every participant and guest of the meeting not picked yet, in the picker's order. */
export const addEveryone = (list: Picked[], options: PersonOption[]) => options.reduce((acc, o) => addPicked(acc, o.value, options), list);

export const removePicked = (list: Picked[], index: number) => list.filter((_, i) => i !== index);

/** The options the add-select still offers (people already picked are left out). */
export const availableOptions = <O extends PersonOption>(options: O[], list: Picked[]) => options.filter((o) => !list.some((p) => p.value === o.value));

/** Request body for PATCH/POST `assignees`: resolved people only, no duplicates. Unresolved AI names cannot be sent
 *  (the API needs a user_id or a guest_id), so a changed list drops them. */
export function assigneesPayload(list: Picked[]): Person[] {
  const seen = new Set<string>();
  const out: Person[] = [];
  for (const p of list) {
    const x = parsePerson(p.value);
    if (x && !seen.has(p.value)) { seen.add(p.value); out.push(x); }
  }
  return out;
}

const sameList = (a: Picked[], b: Picked[]) => a.length === b.length && a.every((p, i) => p.value === b[i].value);
/** True when the list blocks confirm: nobody, or a name nobody resolved (same rule as localBlockers). */
export const needsPerson = (list: Picked[]) => !list.length || list.some((p) => !p.value);

const EVERYONE = "*";

/** Chips with × to remove, an add-select of the people not picked yet and a "Mọi người" button (D17).
 *  `compact` (review table row): "Mọi người" is the first entry of the add-select instead of a button. */
export function AssigneePicker({ id, value, onChange, options, compact, disabled, warn, label }: {
  id?: string; value: Picked[]; onChange: (next: Picked[]) => void; options: PersonOption[];
  compact?: boolean; disabled?: boolean; warn?: boolean; label?: string;
}) {
  const self = useSelfName();
  const left = availableOptions(options, value);
  const full = value.length >= MAX_ASSIGNEES;
  // An unresolved AI name must be removed first: any change rebuilds the list and would drop it silently.
  const unresolved = value.some((p) => !p.value);
  const canAdd = !disabled && !full && !unresolved && left.length > 0;
  const add = (v: string) => onChange(v === EVERYONE ? addEveryone(value, options) : addPicked(value, v, options));
  return (
    <div className={`as-picker ${warn ? "warn" : ""}`}>
      <div className="tags-input as-chips" role="list" aria-label={label ?? t.review.assignee}>
        {!value.length && <span className="hint">{t.common.unassigned}</span>}
        {value.map((p, i) => {
          const bad = !p.value;
          const uid = p.value.startsWith("u:") ? Number(p.value.slice(2)) : null;
          const name = bad ? `${p.name || t.review.unresolved} (?)` : self(uid, p.name);
          return (
            <span key={p.value || `?${i}`} role="listitem" className={`tag ${bad ? "warn" : ""}`}
                  title={bad ? t.review.unresolvedHint(p.name || "?") : undefined}>
              {name}
              <button type="button" aria-label={t.review.removePerson(name)} disabled={disabled} onClick={() => onChange(removePicked(value, i))}>
                <Icon name="x" size={12} />
              </button>
            </span>
          );
        })}
      </div>
      <div className="as-add">
        <Select id={id} value="" onChange={add} disabled={!canAdd}
                aria-label={label ? `${t.review.addPerson}: ${label}` : t.review.addPerson}
                placeholder={left.length ? t.review.addPerson : t.review.noOneLeft}
                options={compact && left.length ? [{ value: EVERYONE, label: t.review.everyone, text: t.review.everyone }, ...left] : left} />
        {!compact && (
          <Button variant="soft" size="sm" disabled={!canAdd} title={t.review.everyoneHint} onClick={() => add(EVERYONE)}>
            <Icon name="plus" size={13} /> {t.review.everyone}
          </Button>
        )}
      </div>
      {!disabled && unresolved && <p className="hint warn">{t.review.removeUnresolvedFirst}</p>}
      {!disabled && full && <p className="hint">{t.review.maxPeople(MAX_ASSIGNEES)}</p>}
    </div>
  );
}

function errText(e: unknown) {
  return e instanceof ApiError ? e.message : e ? t.common.networkError : null;
}

// Same limits as the backend (TaskPatch / TaskCreate). A deadline is a local date AND time, YYYY-MM-DDTHH:MM (D10).
const title = z.string().trim().min(1, t.review.errTitle).max(300, t.review.errTitle);
const deadline = z.string().regex(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})?$/, t.review.errDeadline);
// value "" = an unresolved AI name, else personValue(): "u:<user_id>" or "g:<guest_id>" (D17: several people)
const assignees = z.array(z.object({ value: z.string(), name: z.string() })).max(MAX_ASSIGNEES);

export const editSchema = z.object({ title, deadline, deadline_text: z.string().trim().max(300), assignees });
export const addSchema = z.object({
  title, deadline, assignees,
  evidence: z.array(z.string()).min(1, t.review.errEvidence).max(5, t.review.errEvidence),
});
type EditForm = z.infer<typeof editSchema>;
type AddForm = z.infer<typeof addSchema>;

/** Edit title / deadline / original deadline words / assignees of one task (evidence and confidence are read-only). */
export function TaskEditDialog({ m, task, onClose }: { m: Meeting; task: Task; onClose: () => void }) {
  const update = useUpdateTask(m.meeting_id);
  const toast = useToast();
  const before = useMemo(() => pickedFromRows(task.assignees), [task]);
  const { register, control, handleSubmit, formState: { errors } } = useForm<EditForm>({
    resolver: zodResolver(editSchema),
    defaultValues: { title: task.title, deadline: task.deadline ?? "", deadline_text: task.deadline_text ?? "", assignees: before },
  });
  const save = handleSubmit((v) => update.mutate({
    taskId: task.task_id,
    patch: {
      title: v.title,
      deadline: v.deadline || null,
      deadline_text: v.deadline_text || null,
      // only a changed list is sent: it replaces the whole list on the server
      ...(!sameList(v.assignees, before) ? { assignees: assigneesPayload(v.assignees) } : {}),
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
          <Controller control={control} name="assignees" render={({ field }) => (
            <AssigneePicker id="edWho" value={field.value} onChange={field.onChange} options={personOptions(m)} warn={needsPerson(field.value)} />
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
    defaultValues: { title: "", deadline: "", assignees: [], evidence: [] },
  });
  const picked = watch("evidence");
  const names = useMemo(() => Object.fromEntries(transcript.speakers.map((s, i) => [s.speaker_id, s.display_name ?? t.speakers.voice(i + 1)])), [transcript]);
  const segs = transcript.segments.filter((g) => !q || g.text.toLowerCase().includes(q.toLowerCase()));
  const save = handleSubmit((v) => create.mutate({
    title: v.title, assignees: assigneesPayload(v.assignees), deadline: v.deadline || null, deadline_text: null,
    evidence: v.evidence.map((segment_id) => ({ segment_id })),
  }, { onSuccess: () => { toast(t.review.saved); onClose(); } }));
  return (
    <Modal open wide onOpenChange={(o) => !o && onClose()} title={t.review.add} description={t.review.addSub}
           footer={<><Button variant="outline" onClick={onClose}>{t.common.cancel}</Button><Button type="submit" form="taskAdd" busy={create.isPending}>{t.common.save}</Button></>}>
      <form id="taskAdd" className="flex flex-col gap-4" noValidate onSubmit={save}>
        <Field label={t.review.titleLabel} htmlFor="adTitle" error={errors.title?.message}>
          <Input id="adTitle" autoFocus {...register("title")} />
        </Field>
        <Field label={t.review.assignee} htmlFor="adWho">
          <Controller control={control} name="assignees" render={({ field }) => (
            <AssigneePicker id="adWho" value={field.value} onChange={field.onChange} options={personOptions(m)} />
          )} />
        </Field>
        <Field label={t.review.deadline} htmlFor="adDl" error={errors.deadline?.message}>
          <Input id="adDl" type="datetime-local" {...register("deadline")} style={{ maxWidth: 260 }} />
        </Field>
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
