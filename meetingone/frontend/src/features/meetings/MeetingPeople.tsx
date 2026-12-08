import { useState } from "react";
import { useAddGuest, useRemoveGuest, useSetMeetingProject } from "@/api/meetings";
import type { Meeting } from "@/api/types";
import { useProjects } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { Avatar, Button, Field, Icon, Input, Modal, Select, useToast } from "@/ui";
import type { SelectOption } from "@/ui/Select";
import { t } from "@/i18n";
import { MAX_GUESTS, attachError, cleanName, guestError, guestNameError } from "./guestNames";

/** Host adds or removes guests (D16: a name only, no account and no access) while the meeting is not confirmed. */
function GuestsDialog({ m, onClose }: { m: Meeting; onClose: () => void }) {
  const add = useAddGuest(m.meeting_id);
  const remove = useRemoveGuest(m.meeting_id);
  const toast = useToast();
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const submit = () => {
    const n = cleanName(name);
    if (!n) return;
    const bad = guestNameError(n);
    if (bad) return setErr(bad);
    if (m.guests.length >= MAX_GUESTS) return setErr(t.guests.errMax);
    setErr(null);
    add.mutate(n, { onSuccess: () => { setName(""); toast(t.guests.added); }, onError: (e) => setErr(guestError(e)) });
  };
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={t.guests.dialogTitle} description={t.guests.hint}
           footer={<Button variant="outline" onClick={onClose}>{t.common.close}</Button>}>
      <div className="chips">
        {m.guests.length ? m.guests.map((g) => (
          <span key={g.guest_id} className="person-chip">
            <Avatar name={g.display_name} id={`g:${g.guest_id}`} size={24} /> {g.display_name} <span className="hint">· {t.guests.tag}</span>
            <button type="button" className="x" aria-label={t.guests.remove(g.display_name)} disabled={remove.isPending}
                    onClick={() => { setErr(null); remove.mutate(g.guest_id, { onSuccess: () => toast(t.guests.removed), onError: (e) => setErr(guestError(e)) }); }}>
              <Icon name="x" size={10} />
            </button>
          </span>
        )) : <span className="hint">{t.guests.none}</span>}
      </div>
      <Field label={t.guests.addLabel} htmlFor="mgGuest" error={err}>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <Input id="mgGuest" autoFocus placeholder={t.guests.addPh} maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          <Button type="submit" variant="outline" busy={add.isPending} disabled={!name.trim()}>{t.guests.add}</Button>
        </form>
      </Field>
    </Modal>
  );
}

/** Host attaches the meeting to one of their active projects, or detaches it (also after confirm). */
function ProjectDialog({ m, onClose }: { m: Meeting; onClose: () => void }) {
  const projects = useProjects(false);
  const me = useUser();
  const set = useSetMeetingProject(m.meeting_id);
  const toast = useToast();
  const current = m.project ? String(m.project.project_id) : "";
  const [value, setValue] = useState(current);
  // the server refuses (403) a project whose owner is someone else who did not take part in this meeting
  const ownerIn = (ownerId: number | undefined) => ownerId == null || ownerId === me.user_id || m.participants.some((x) => x.user_id === ownerId);
  const options: SelectOption[] = (projects.data?.items ?? []).map((p) => ownerIn(p.owner?.user_id)
    ? { value: String(p.project_id), label: p.name }
    : { value: String(p.project_id), label: t.attach.ownerAbsent(p.name), disabled: true });
  // the current project may be archived or one I am not a member of: show it, but it cannot be picked again
  if (m.project && projects.data && !options.some((o) => o.value === current))
    options.unshift({ value: current, label: t.attach.notListed(m.project.name), disabled: true });
  const save = () => {
    if (value === current) return onClose(); // nothing changed: no request
    set.mutate(value ? Number(value) : null, { onSuccess: () => { toast(t.attach.saved); onClose(); } });
  };
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={t.attach.title} description={t.attach.sub}
           footer={<>
             <Button variant="outline" onClick={onClose}>{t.common.cancel}</Button>
             <Button busy={set.isPending} onClick={save}>
               {t.common.save}
             </Button>
           </>}>
      <Field label={t.attach.label} htmlFor="mpProject" error={attachError(set.error)}>
        <Select id="mpProject" className="input-sel" aria-label={t.attach.label} value={value} onChange={setValue}
                emptyLabel={t.attach.none} options={options} />
      </Field>
    </Modal>
  );
}

/** Under the meeting header: the project (host can change it) and the guests (host can manage them before confirm). */
export function MeetingPeople({ m }: { m: Meeting }) {
  const [dialog, setDialog] = useState<"guests" | "project" | null>(null);
  const host = m.my_role === "host";
  const editGuests = host && m.review_state !== "confirmed";
  return (
    <>
      <div className="m-meta" style={{ marginTop: 6 }}>
        <span>{t.attach.label}: <b>{m.project?.name ?? t.attach.none}</b></span>
        {host && <Button variant="soft" size="sm" aria-label={t.attach.changeAria(m.title || m.audio?.file_name || m.meeting_id)}
                         onClick={() => setDialog("project")}>{t.attach.change}</Button>}
        {(m.guests.length > 0 || editGuests) && <>
          <span>·</span>
          <span>{t.guests.label}:</span>
          {m.guests.map((g) => <span key={g.guest_id} className="pill p-neutral" title={t.guests.hint}>{g.display_name}</span>)}
          {!m.guests.length && <span className="hint">{t.guests.none}</span>}
          {editGuests && <Button variant="soft" size="sm" onClick={() => setDialog("guests")}><Icon name="plus" size={12} /> {t.guests.manage}</Button>}
        </>}
      </div>
      {dialog === "guests" && <GuestsDialog m={m} onClose={() => setDialog(null)} />}
      {dialog === "project" && <ProjectDialog m={m} onClose={() => setDialog(null)} />}
    </>
  );
}
