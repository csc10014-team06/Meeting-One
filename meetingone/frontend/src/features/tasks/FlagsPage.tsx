import { useState } from "react";
import { useMeeting } from "@/api/meetings";
import type { FlagItem } from "@/api/types";
import { type Resolve, useFlags, useResolveFlag } from "@/api/work";
import { useSelfName } from "@/app/AuthProvider";
import { fmtAgo, fmtDeadline } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Avatar, Button, Chip, Empty, ErrorBox, Menu, Modal, Select, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { TrelloLink } from "@/features/meetings/TrelloExport";
import { errorText } from "@/api/errorText";

type Mode = "keep" | "edit" | "reassign" | "remove";

/** Who a flag can be given to (D17): anyone in the meeting except the person who flagged it (the server refuses them).
 *  Other assignees stay in the list: picking one just takes the flagger off the task. */
export const reassignOptions = <P extends { user_id: number }>(participants: P[], f: Pick<FlagItem, "by">) =>
  participants.filter((p) => p.user_id !== f.by?.user_id);

function ResolveDialog({ f, mode, preset, onClose }: { f: FlagItem; mode: Mode; preset?: number; onClose: () => void }) {
  const resolve = useResolveFlag();
  const toast = useToast();
  const m = useMeeting(f.task.meeting.meeting_id);
  const by = f.by?.display_name ?? "?";
  const [reply, setReply] = useState("");
  const [title, setTitle] = useState(f.task.title);
  const [deadline, setDeadline] = useState(f.task.deadline ?? "");
  const [who, setWho] = useState(preset ? String(preset) : f.suggested ? String(f.suggested.user_id) : "");
  const [err, setErr] = useState<string | null>(null);
  const people = reassignOptions(m.data?.participants ?? [], f)
    .map((p) => ({ value: String(p.user_id), label: p.full_name || p.display_name }));
  const submit = () => {
    let body: Resolve;
    if (mode === "edit") {
      if (!title.trim()) return setErr(t.review.errTitle);
      if (deadline && !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(deadline)) return setErr(t.review.errDeadline);
      body = { action: "edit", title: title.trim(), deadline: deadline || null, reply: reply.trim() || null };
    } else if (mode === "reassign") {
      if (!who) return setErr(t.flags.giveTo);
      body = { action: "reassign", user_id: Number(who), reply: reply.trim() || null };
    } else body = { action: mode, reply: reply.trim() || null };
    resolve.mutate({ flagId: f.flag_id, body }, {
      onSuccess: () => {
        const name = people.find((p) => p.value === who)?.label ?? "";
        toast(mode === "keep" ? t.flags.kept : mode === "edit" ? t.flags.edited : mode === "remove" ? t.flags.removedToast : t.flags.reassigned(String(name)));
        onClose();
      },
      onError: (e) => setErr(errorText(e)),
    });
  };
  const head = {
    keep: [t.flags.keepTitle, t.flags.keepSub, t.flags.keepBtn],
    edit: [t.flags.editTitle, t.flags.editSub(by), t.flags.saveTask],
    reassign: [t.flags.reTitle, t.flags.reSub, t.flags.reBtn],
    remove: [t.flags.removeTitle, t.flags.removeSub, t.flags.removeBtn],
  }[mode];
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={head[0]} description={head[1]}
      footer={<>
        <Button variant="outline" onClick={onClose}>{t.common.cancel}</Button>
        <Button variant={mode === "remove" ? "danger" : "dark"} busy={resolve.isPending} onClick={submit}>{head[2]}</Button>
      </>}>
      {mode !== "edit" && <div className="task-name">{f.task.title}</div>}
      {mode === "edit" && <>
        <div className="field">
          <label className="field-label" htmlFor="eTitle">{t.flags.task}</label>
          <textarea className="input" id="eTitle" maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="field">
          <label className="field-label" htmlFor="eDue">{t.flags.deadline}</label>
          <input className="input" id="eDue" type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
        </div>
      </>}
      {mode === "reassign" && (
        <div className="field">
          <span className="field-label">{t.flags.giveTo}</span>
          <Select className="input-sel" aria-label={t.flags.giveTo} value={who} onChange={setWho} placeholder={t.review.choosePerson} options={people} />
        </div>
      )}
      <div className="field">
        <label className="field-label" htmlFor="kMsg">{t.flags.replyTo(by)} <span className="opt">{t.tm.optional}</span></label>
        <textarea className="input" id="kMsg" maxLength={500} placeholder={t.flags.replyPh} value={reply} onChange={(e) => setReply(e.target.value)} />
      </div>
      {err && <p className="err-text" role="alert">{err}</p>}
    </Modal>
  );
}

function FlagCard({ f, onAct }: { f: FlagItem; onAct: (mode: Mode, preset?: number) => void }) {
  const blocked = f.reason === "blocked";
  const self = useSelfName();
  const tk = f.task;
  return (
    <article className="card flag-card" data-testid="flag-card">
      <div className="top">
        <div>
          <Avatar name={f.by?.display_name} id={f.by?.user_id} src={f.by?.avatar_url} size={28} /> {t.flags.flagged(self(f.by?.user_id, f.by?.display_name) ?? "?")}
          <span className={`reason-pill ${blocked ? "warning" : "danger"}`}>{t.tm.reasons[f.reason]}</span>
        </div>
        <span className="hint">{fmtAgo(f.created_at)}</span>
      </div>
      <div className="tbox">
        <b>{tk.title}</b>
        <span className="meta">
          {tk.project?.name ?? t.project.noProject} · {tk.meeting.title || tk.meeting.meeting_date}
          {" · "}{t.flags.assignedTo(tk.assignees.map((a) => self(a.user_id, a.display_name, true)).filter(Boolean).join(", ") || t.flags.nobody)}
          {" · "}{tk.deadline ? t.flags.due(fmtDeadline(tk.deadline)) : t.myTasks.noDate}
        </span>
        {tk.evidence.slice(0, 1).map((e) => <span key={e.segment_id + e.quote}><EvidenceChip meetingId={tk.meeting.meeting_id} ev={e} /></span>)}
      </div>
      {f.note && <p className="note">“{f.note}”</p>}
      {f.suggested && (
        <p className="sugg">
          {t.flags.suggested} {self(f.suggested.user_id, f.suggested.display_name)} <Avatar name={f.suggested.display_name} id={f.suggested.user_id} src={f.suggested.avatar_url} size={20} />
        </p>
      )}
      {/* v3: one recommended action + one secondary, the rest in ⋯ (edit · assign someone else · remove) */}
      <div className="actions">
        {f.suggested
          ? <Button onClick={() => onAct("reassign", f.suggested!.user_id)}>{t.flags.reassignTo(self(f.suggested.user_id, f.suggested.display_name, true))}</Button>
          : <Button onClick={() => onAct("keep")}>{blocked ? t.flags.keepReply : t.flags.keep}</Button>}
        {f.suggested
          ? <Button variant="outline" onClick={() => onAct("keep")}>{blocked ? t.flags.keepReply : t.flags.keep}</Button>
          : <Button variant="outline" onClick={() => onAct("edit")}>{blocked ? t.v3.editDeadline : t.flags.edit}</Button>}
        <Menu label={`${t.v3.more}: ${tk.title}`} items={[
          f.suggested ? { label: t.flags.edit, onSelect: () => onAct("edit") } : null,
          { label: t.flags.reassign, onSelect: () => onAct("reassign") },
          { label: t.flags.remove, danger: true, onSelect: () => onAct("remove") },
        ]} />
        <TrelloLink url={tk.trello_url} title={tk.title} />
      </div>
    </article>
  );
}

/** 17 · Flags to resolve (v2, host): flags members sent from My tasks on meetings I host or projects I
 *  own. Keep (with a reply), edit, reassign or remove; the people involved are notified. */
export function FlagsPage() {
  const q = useFlags();
  const [proj, setProj] = useState<number | "all">("all");
  const [showDone, setShowDone] = useState(false);
  const [acting, setActing] = useState<{ f: FlagItem; mode: Mode; preset?: number } | null>(null);
  if (q.isLoading) return <Spinner label={t.common.loading} />;
  if (q.isError) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const all = q.data?.items ?? [];
  const list = all.filter((f) => proj === "all" || f.task.project?.project_id === proj);
  const done = q.data?.resolved ?? [];
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.flags.title}</h1>
          <p>{t.flags.sub(all.length)}</p>
        </div>
      </header>
      {(q.data?.projects.length ?? 0) > 1 && (
        <div className="chips" role="group" aria-label={t.tm.filterProject}>
          <Chip pressed={proj === "all"} onClick={() => setProj("all")}>{t.tm.allProjects}</Chip>
          {q.data!.projects.map((p) => <Chip key={p.project_id} pressed={proj === p.project_id} onClick={() => setProj(p.project_id)}>{p.name}</Chip>)}
        </div>
      )}
      {list.length ? list.map((f) => <FlagCard key={f.flag_id} f={f} onAct={(mode, preset) => setActing({ f, mode, preset })} />)
        : <section className="card empty"><Empty title={t.flags.none}>{t.flags.noneSub}</Empty></section>}
      <section className="card box">
        <h2>
          {t.flags.resolved(done.length)}
          <button className="link-btn" type="button" onClick={() => setShowDone((v) => !v)}>{showDone ? t.flags.hide : t.flags.show}</button>
        </h2>
        {showDone && done.map((f) => (
          <div key={f.flag_id} className="list-row">
            <span>
              <span className="t">{f.task.title}</span>
              <small>{t.flags.resolution[f.resolution ?? ""] ?? f.resolution}{f.reply ? ` · “${f.reply}”` : ""}</small>
            </span>
            <span className="hint">{fmtAgo(f.resolved_at)}</span>
          </div>
        ))}
      </section>
      {acting && <ResolveDialog f={acting.f} mode={acting.mode} preset={acting.preset} onClose={() => setActing(null)} />}
    </>
  );
}
