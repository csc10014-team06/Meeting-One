import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useUserSearch } from "@/api/auth";
import { ApiError } from "@/api/client";
import { keys, uploadMeeting, useServerFlags } from "@/api/meetings";
import { usePlan, usePlans } from "@/api/plans";
import type { UserBrief } from "@/api/types";
import { useProjects } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { Avatar, Button, Card, Field, Icon, Input, Select } from "@/ui";
import { t } from "@/i18n";
import { FlowSteps } from "./common";
import { MAX_GUESTS, cleanName, foldName, guestError, guestNameError } from "./guestNames";
import { uploadErrorText } from "./uploadErrors";

const EXT = [".wav", ".mp3", ".m4a", ".webm"];
const MAX_MB = 200;

function checkFile(f: File): string | null {
  const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
  if (!EXT.includes(ext)) return t.newMeeting.badType;
  if (f.size > MAX_MB * 1024 * 1024) return t.newMeeting.tooBig;
  if (f.size === 0) return t.newMeeting.emptyFile; // the server refuses an empty file (422)
  return null;
}

// The backend checks again (check_audio_file): 415 for the type, 413 for the size.
export const newMeetingSchema = z.object({
  project: z.string(), // "" = no project, else a project_id
  title: z.string().trim().max(200, t.newMeeting.errTitle),
  meeting_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, t.newMeeting.errDate),
  people: z.array(z.custom<UserBrief>()),
  file: z.custom<File | null>().superRefine((f, ctx) => {
    const e = f ? checkFile(f) : t.newMeeting.needFile;
    if (e) ctx.addIssue({ code: z.ZodIssueCode.custom, message: e });
  }),
  // v2: everyone in the recording agreed to be recorded (the audio goes to DeepInfra and Gemini)
  consent: z.boolean().refine((v) => v, t.newMeeting.errConsent),
});
type Form = z.infer<typeof newMeetingSchema>;

const mb = (n: number) => `${(n / 1024 / 1024).toFixed(1)} MB`;

/** 03 · New meeting (v2 sections with the project picker; without start time, Google Meet and keyword fields).
 *  Picking a project adds its members as participants (the host can remove people). */
export function NewMeetingPage() {
  const me = useUser();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const linkedId = Number(params.get("plan") ?? 0);
  const linked = usePlan(linkedId);
  const allPlans = usePlans();
  const planOptions = (allPlans.data?.items ?? [])
    .filter((p) => p.status !== "cancelled" && !p.meeting_id)
    .sort((a, b) => b.starts_at.localeCompare(a.starts_at))
    .map((p) => ({ value: String(p.plan_id), label: `${p.title} (${p.starts_at.slice(8, 10)}/${p.starts_at.slice(5, 7)} ${p.starts_at.slice(11, 16)})` }));
  const projects = useProjects(false);
  const { register, handleSubmit, watch, setValue, getValues, formState: { errors } } = useForm<Form>({
    resolver: zodResolver(newMeetingSchema),
    defaultValues: { project: params.get("project") ?? "", title: "", meeting_date: new Date().toLocaleDateString("sv-SE"), people: [], file: null, consent: false },
  });
  const people = watch("people");
  const project = watch("project");
  // the server needs the project owner among the participants (else 403): their chip cannot be removed
  const ownerId = projects.data?.items.find((x) => String(x.project_id) === project)?.owner?.user_id ?? null;
  const projectOptions = (projects.data?.items ?? []).map((p) => ({ value: String(p.project_id), label: p.name }));
  const chooseProject = (v: string) => {
    setValue("project", v);
    const p = projects.data?.items.find((x) => String(x.project_id) === v);
    if (p) setValue("people", p.members.filter((x) => x.user_id !== me.user_id));
  };
  // preselected from a project page (?project=ID): fill its members once the list is loaded
  const filled = useRef(false);
  useEffect(() => {
    if (filled.current || !projects.data || linkedId > 0) return; // a linked plan fills these itself
    filled.current = true;
    const pre = getValues("project") || String(projects.data.items[0]?.project_id ?? "");
    if (pre) chooseProject(pre);
  }, [projects.data]); // eslint-disable-line react-hooks/exhaustive-deps
  // ?plan=ID (from a planned meeting): fill title, date, project and people from the plan once it is loaded
  const planFilled = useRef<number | null>(null);
  useEffect(() => {
    const pl = linked.data;
    if (!pl || planFilled.current === pl.plan_id) return;
    planFilled.current = pl.plan_id;
    setValue("title", pl.title);
    setValue("meeting_date", pl.starts_at.slice(0, 10));
    if (pl.project) setValue("project", String(pl.project.project_id));
    const ids = new Set<number>();
    setValue("people", [pl.organizer, ...pl.attendees].filter((u): u is UserBrief => !!u && u.user_id !== me.user_id && !ids.has(u.user_id) && !!ids.add(u.user_id)));
  }, [linked.data]); // eslint-disable-line react-hooks/exhaustive-deps
  // the server needs the project owner among the participants (403 otherwise): add them when the plan left them out
  useEffect(() => {
    const owner = projects.data?.items.find((x) => String(x.project_id) === project)?.members.find((x) => x.user_id === ownerId);
    if (!linked.data || !owner || owner.user_id === me.user_id || people.some((x) => x.user_id === owner.user_id)) return;
    setValue("people", [...people, owner]);
  }, [linked.data, projects.data, project, ownerId, people]); // eslint-disable-line react-hooks/exhaustive-deps
  const file = watch("file");
  const consent = watch("consent");
  const [q, setQ] = useState("");
  const [pickErr, setPickErr] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [guests, setGuests] = useState<string[]>([]);
  const [guestDraft, setGuestDraft] = useState("");
  const [guestErr, setGuestErr] = useState<string | null>(null);
  /** Adds the typed guest; returns the new guest list, or null (and shows the error) when the name is not valid. */
  const addGuest = (): string[] | null => {
    const name = cleanName(guestDraft);
    if (!name) return guests;
    // the server also checks participants' nicknames, which this page does not know
    const taken = [me.display_name, me.full_name, ...people.flatMap((p) => [p.display_name, p.full_name ?? ""]), ...guests];
    const bad = guestNameError(name) ?? (guests.length >= MAX_GUESTS ? t.guests.errMax : null)
      ?? (taken.some((x) => x && foldName(x) === foldName(name)) ? t.guests.errDup(name) : null);
    if (bad) {
      setGuestErr(bad);
      return null;
    }
    const next = [...guests, name];
    setGuests(next);
    setGuestDraft("");
    setGuestErr(null);
    return next;
  };
  const input = useRef<HTMLInputElement>(null);
  const search = useUserSearch(q);
  const { privateDirectory } = useServerFlags();
  const results = (search.data ?? []).filter((u) => u.user_id !== me.user_id && !people.some((p) => p.user_id === u.user_id));

  const setPeople = (v: UserBrief[]) => setValue("people", v);
  const pick = (f: File | undefined) => {
    if (!f) return;
    const e = checkFile(f);
    setPickErr(e);
    if (e) return;
    setValue("file", f, { shouldValidate: true });
    if (!getValues("title")) setValue("title", f.name.replace(/\.[^.]+$/, "").slice(0, 200));
  };
  const fileErr = pickErr ?? errors.file?.message ?? null;

  const submit = handleSubmit(async (v) => {
    if (!v.file) return;
    // a guest name typed but not added yet is added now, or blocks the upload with its error
    const guestList = addGuest();
    if (!guestList) return;
    const form = new FormData();
    form.append("file", v.file);
    form.append("title", v.title);
    form.append("meeting_date", v.meeting_date);
    form.append("participant_ids", v.people.map((p) => p.user_id).join(","));
    if (v.project) form.append("project_id", v.project);
    if (linked.data) form.append("plan_id", String(linked.data.plan_id));
    for (const g of guestList) form.append("guest_names", g);
    setErr(null);
    setProgress(0);
    try {
      const m = await uploadMeeting(form, setProgress);
      qc.invalidateQueries({ queryKey: keys.meetings });
      nav(`/meetings/${m.meeting_id}/processing`);
    } catch (e) {
      setProgress(null);
      setErr(e instanceof ApiError ? (e.details.field === "guest_names" ? guestError(e) : uploadErrorText(e)) : t.common.networkError);
    }
  });

  const uploading = progress !== null;
  return (
    <form className="form-col nm-page" noValidate onSubmit={submit}>
      <div className="nm-head">
        <div className="crumbs"><Link to="/">{t.nav.home}</Link><Icon name="chevron-right" size={14} />{t.fig.uploadTitle}</div>
        <h1 className="page-title">{t.fig.uploadTitle}</h1>
        <p className="lead">{t.newMeeting.sub}</p>
        <FlowSteps current={0} />
      </div>

      {/* v3 (Figma 09): meeting details on the left, the recording, consent and upload on the right */}
      <div className="nm-grid">
      <div className="nm-col">
      {linked.data ? (
        <Card className="form-card nm-plan">
          <span className="field-label">{t.plans.linkedPlan} <span className="opt">{t.plans.optional}</span></span>
          <div className="nm-plan-row">
            <span className="dt"><small>{t.fig.monthShort(Number(linked.data.starts_at.slice(5, 7)))}</small><b>{linked.data.starts_at.slice(8, 10)}</b></span>
            <span className="tl-t">
              <b>{linked.data.title}</b>
              <small>{linked.data.starts_at.slice(11, 16)}–{linked.data.ends_at.slice(11, 16)} · {t.plans.hosts(linked.data.organizer?.display_name ?? "?")}</small>
            </span>
            <button type="button" className="link-btn" onClick={() => { planFilled.current = null; const n = new URLSearchParams(params); n.delete("plan"); setParams(n, { replace: true }); }}>{t.plans.unlinkPlan}</button>
          </div>
        </Card>
      ) : planOptions.length > 0 && (
        <Card className="form-card nm-plan">
          <Field label={<>{t.plans.linkedPlan} <span className="opt">{t.plans.optional}</span></>} htmlFor="nmPlan">
            <Select id="nmPlan" className="input-sel" aria-label={t.plans.linkedPlan} value=""
                    emptyLabel="—" options={planOptions}
                    onChange={(v) => {
                      if (!v) return;
                      const n = new URLSearchParams(params);
                      n.set("plan", v);
                      setParams(n, { replace: true });
                    }} />
          </Field>
        </Card>
      )}
      <Card className="form-card">
        <h3>{t.nm2.secProject}</h3>
        <Field label={t.nm2.project} htmlFor="nmProject">
          <Select id="nmProject" className="input-sel" aria-label={t.nm2.project} value={project} onChange={chooseProject}
                  emptyLabel={t.nm2.noProject} options={projectOptions} />
        </Field>
        <div className="note-hl">{project ? t.nm2.projectHint : t.nm2.oneOff}</div>
      </Card>

      <Card className="form-card">
        <h3>{t.nm2.secDetails}</h3>
        <div className="grid2">
          <Field label={t.newMeeting.meetingTitle} htmlFor="nmTitle" error={errors.title?.message}>
            <Input id="nmTitle" placeholder={t.newMeeting.meetingTitlePh} maxLength={200} {...register("title")} />
          </Field>
          <Field label={t.newMeeting.date} htmlFor="nmDate" error={errors.meeting_date?.message}>
            <Input id="nmDate" type="date" {...register("meeting_date")} />
          </Field>
        </div>
        <span className="hint">{t.newMeeting.dateHint}</span>
      </Card>

      <Card className="form-card">
        <h3>{t.nm2.secPeople} {project && <span className="pill p-info" style={{ marginLeft: 6 }}>{t.nm2.fromProject}</span>}</h3>
        <span className="hint">{t.newMeeting.peopleHint}</span>
        {privateDirectory && <span className="hint">{t.newMeeting.peopleExact}</span>}
        <Input aria-label={t.newMeeting.peopleSearch} placeholder={t.newMeeting.peopleSearch} value={q} onChange={(e) => setQ(e.target.value)}
               onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} />
        {q.trim() && results.length > 0 && (
          <div className="people-results">
            {results.map((u) => (
              <button key={u.user_id} type="button" onClick={() => { setPeople([...people, u]); setQ(""); }}>
                <Avatar name={u.display_name} id={u.user_id} src={u.avatar_url} />
                <span className="flex-1"><b>{u.display_name}</b> <small>{u.full_name} · {u.email}</small></span>
                <small>{u.has_voice_sample ? t.newMeeting.hasVoice : t.newMeeting.noVoice}</small>
              </button>
            ))}
          </div>
        )}
        <div className="chips">
          <span className="person-chip"><Avatar name={me.display_name} id={me.user_id} src={me.avatar_url} size={24} /> {me.display_name} <span className="hint">· {t.common.host}</span></span>
          {people.map((p) => (
            <span key={p.user_id} className="person-chip">
              <Avatar name={p.display_name} id={p.user_id} src={p.avatar_url} size={24} /> {p.display_name}
              {p.user_id === ownerId ? <span className="hint">· {t.project.owner}</span> : <button type="button" className="x" aria-label={t.newMeeting.removePerson(p.display_name)} onClick={() => setPeople(people.filter((x) => x.user_id !== p.user_id))}>
                <Icon name="x" size={10} />
              </button>}
            </span>
          ))}
          {guests.map((g) => (
            <span key={g} className="person-chip">
              <Avatar name={g} id={`g:${g}`} size={24} /> {g} <span className="hint">· {t.guests.tag}</span>
              <button type="button" className="x" aria-label={t.guests.remove(g)} onClick={() => setGuests(guests.filter((x) => x !== g))}>
                <Icon name="x" size={10} />
              </button>
            </span>
          ))}
        </div>
        <Field label={t.guests.addLabel} htmlFor="nmGuest" hint={t.guests.hint} error={guestErr}>
          <div className="flex gap-2">
            <Input id="nmGuest" placeholder={t.guests.addPh} maxLength={60} value={guestDraft} onChange={(e) => setGuestDraft(e.target.value)}
                   onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addGuest(); } }} />
            <Button variant="outline" onClick={() => addGuest()} disabled={!guestDraft.trim()}>{t.guests.add}</Button>
          </div>
        </Field>
      </Card>
      </div>

      <div className="nm-col nm-side">
      <Card className="form-card">
        <h3>{t.nm2.secAudio}</h3>
        {!file ? (
          <div
            className={`dropzone ${over ? "over" : ""}`}
            role="button"
            tabIndex={0}
            onClick={() => input.current?.click()}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}
          >
            <span className="ic"><Icon name="upload" size={22} /></span>
            <b>{t.newMeeting.drop}</b>
            <span className="hint">{t.newMeeting.dropHint}</span>
          </div>
        ) : (
          <div className="file-row">
            <span className="file-ic"><Icon name="wave" size={20} /></span>
            <div className="meta">
              <b>{file.name}</b>
              <span className="hint">{mb(file.size)}{uploading ? ` · ${t.newMeeting.uploading(Math.round((progress ?? 0) * 100))}` : ""}</span>
              {uploading && <div className="bar"><i style={{ width: `${Math.round((progress ?? 0) * 100)}%` }} /></div>}
            </div>
            {!uploading && <Button variant="outline" size="sm" onClick={() => setValue("file", null)}>{t.newMeeting.remove}</Button>}
          </div>
        )}
        <input ref={input} type="file" accept={EXT.join(",")} hidden onChange={(e) => pick(e.target.files?.[0])} />
        {fileErr && <p className="err-text" role="alert">{fileErr}</p>}
      </Card>

      <Card className="form-card consent-card">
        <label className="check-row">
          <input type="checkbox" {...register("consent")} />
          <span><b>{t.newMeeting.consent}</b><small className="hint">{t.auth.privacy}</small></span>
        </label>
        {errors.consent?.message && <p className="err-text" role="alert">{errors.consent.message}</p>}
      </Card>

      <div className="form-foot">
        <span className="hint">{!file || !consent ? t.newMeeting.needBoth : ""}</span>
        {err && <p className="err-text" role="alert">{err}</p>}
        <Link className="btn btn-outline" to="/">{t.common.cancel}</Link>
        <Button type="submit" busy={uploading} disabled={!file || !consent}><Icon name="upload-arrow" size={18} /> {t.newMeeting.submit}</Button>
      </div>

      <Card className="form-card after-card">
        <h3 className="sec-label">{t.fig.afterUpload}</h3>
        <ol className="after-steps">
          {t.fig.afterSteps.map(([b, s]) => <li key={b}><b>{b}</b><span>{s}</span></li>)}
        </ol>
      </Card>
      </div>
      </div>
    </form>
  );
}
