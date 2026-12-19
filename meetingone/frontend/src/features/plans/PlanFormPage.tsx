import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useUserSearch } from "@/api/auth";
import { ApiError } from "@/api/client";
import { canEditPlan, useCreatePlan, usePlan, useUpdatePlan } from "@/api/plans";
import type { MeetingPlanUpdate, UserBrief } from "@/api/types";
import { useProjects } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { fmtLongDate } from "@/lib/time";
import { Avatar, Button, Card, ErrorBox, Field, Icon, Input, Select, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { type PlanDraft, type PlanErrors, draftFromPlan, draftToBody, emptyDraft, serverField, validateDraft } from "./planForm";

/** Figma "Schedule / Create" + "Schedule / Edit": the form on the left, a live invitation preview on the right; the
 *  Cancel / Schedule actions sit in the header with what is still missing. `?project=ID` preselects a project and its
 *  members. Editing sends only the fields that changed. */
export function PlanFormPage() {
  const { id } = useParams();
  const planId = Number(id ?? 0);
  const editing = planId > 0;
  const plan = usePlan(planId);
  if (!editing) return <PlanForm />;
  if (plan.isError) return <ErrorBox error={plan.error} onRetry={() => plan.refetch()} />;
  if (!plan.data) return <Spinner label={t.common.loading} />;
  if (!canEditPlan(plan.data)) return <Navigate to={`/plans/${planId}`} replace />;
  return <PlanForm initial={draftFromPlan(plan.data)} planId={planId} />;
}

function PlanForm({ initial, planId }: { initial?: PlanDraft; planId?: number }) {
  const me = useUser();
  const nav = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();
  const projects = useProjects(false);
  const create = useCreatePlan();
  const update = useUpdatePlan(planId ?? 0);
  const [d, setD] = useState<PlanDraft>(() => initial ?? { ...emptyDraft(), project: params.get("project") ?? "" });
  const [errors, setErrors] = useState<PlanErrors>({});
  const [tried, setTried] = useState(false);
  const [serverErr, setServerErr] = useState<unknown>(null);
  const [q, setQ] = useState("");
  const search = useUserSearch(q);
  const set = <K extends keyof PlanDraft>(k: K, v: PlanDraft[K]) => setD((x) => ({ ...x, [k]: v }));

  const fillFromProject = (pid: string) => {
    const p = projects.data?.items.find((x) => String(x.project_id) === pid);
    // add the project's members to whoever is already invited (never drop someone added by hand)
    setD((x) => ({ ...x, project: pid, people: p ? [...x.people, ...p.members.filter((m) => m.user_id !== me.user_id && !x.people.some((y) => y.user_id === m.user_id))] : x.people }));
  };
  // ?project=ID from a project page: fill its members once the projects are loaded (create only)
  const filled = useRef(false);
  useEffect(() => {
    if (initial || filled.current || !projects.data || !d.project) return;
    filled.current = true;
    fillFromProject(d.project);
  }, [projects.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const live = validateDraft(d);
  const ready = Object.keys(live).length === 0;
  useEffect(() => { if (tried) setErrors(validateDraft(d)); }, [d, tried]);
  const busy = create.isPending || update.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTried(true);
    setServerErr(null);
    const errs = validateDraft(d);
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body = draftToBody(d);
    const onError = (err: unknown) => {
      const field = err instanceof ApiError && err.status === 422 ? serverField(err.details.field) : null;
      if (field) setErrors((x) => ({ ...x, [field]: err instanceof ApiError ? err.message : String(err) }));
      else setServerErr(err);
    };
    if (planId && initial) {
      const before = draftToBody(initial);
      const patch: MeetingPlanUpdate = {};
      if (body.title !== before.title) patch.title = body.title;
      if (body.agenda !== before.agenda) patch.agenda = body.agenda;
      if (body.project_id !== before.project_id) patch.project_id = body.project_id;
      if (body.starts_at !== before.starts_at) patch.starts_at = body.starts_at;
      if (body.ends_at !== before.ends_at) patch.ends_at = body.ends_at;
      if (JSON.stringify(body.attendee_ids) !== JSON.stringify(before.attendee_ids)) patch.attendee_ids = body.attendee_ids;
      if (body.meet_url !== before.meet_url) patch.meet_url = body.meet_url;
      if (!Object.keys(patch).length) return nav(`/plans/${planId}`);
      update.mutate(patch, { onSuccess: () => { toast(t.plans.saved); nav(`/plans/${planId}`); }, onError });
    } else {
      create.mutate(body, { onSuccess: (p) => { toast(t.plans.created); nav(`/plans/${p.plan_id}`); }, onError });
    }
  };

  const results = (search.data ?? []).filter((u) => u.user_id !== me.user_id && !d.people.some((p) => p.user_id === u.user_id));
  const projectOptions = (projects.data?.items ?? []).map((p) => ({ value: String(p.project_id), label: p.name }));
  const projectName = projects.data?.items.find((p) => String(p.project_id) === d.project)?.name;
  const title = planId ? t.plans.editTitle : t.plans.newTitle;

  return (
    <form className="plan-form" noValidate onSubmit={submit}>
      <header className="page-head">
        <div>
          <div className="crumbs"><Link to="/plans">{t.plans.calendar}</Link><Icon name="chevron-right" size={14} />{title}</div>
          <h1 className="page-title">{title}</h1>
        </div>
        <div className="pf-actions">
          {!ready && <span className="hint">{t.plans.needWhat}</span>}
          <Link className="btn btn-soft" to={planId ? `/plans/${planId}` : "/plans"}>{t.common.cancel}</Link>
          <Button type="submit" busy={busy} disabled={tried && !ready}>{busy ? t.plans.saving : planId ? t.plans.save : t.plans.submit}</Button>
        </div>
      </header>
      {serverErr != null && <ErrorBox error={t.plans.errServer} onRetry={() => setServerErr(null)} />}
      <div className="pf-grid">
        <Card className="form-card pf-card">
          <Field label={t.plans.title} htmlFor="pfTitle" error={errors.title}>
            <Input id="pfTitle" maxLength={200} placeholder={t.plans.titlePh} value={d.title} onChange={(e) => set("title", e.target.value)} aria-invalid={!!errors.title} />
          </Field>
          <Field label={t.plans.project} optional={t.plans.optional} htmlFor="pfProject">
            <Select id="pfProject" className="input-sel" aria-label={t.plans.project} value={d.project} onChange={fillFromProject}
                    emptyLabel={t.plans.noProject} placeholder={t.plans.projectPh} options={projectOptions} />
          </Field>
          <div className="pf-when">
            <Field label={t.plans.date} htmlFor="pfDate">
              <Input id="pfDate" type="date" value={d.date} onChange={(e) => set("date", e.target.value)} aria-invalid={!!errors.when} />
            </Field>
            <Field label={t.plans.start} htmlFor="pfStart">
              <Input id="pfStart" type="time" value={d.start} onChange={(e) => set("start", e.target.value)} aria-invalid={!!errors.when} />
            </Field>
            <Field label={t.plans.end} htmlFor="pfEnd">
              <Input id="pfEnd" type="time" value={d.end} onChange={(e) => set("end", e.target.value)} aria-invalid={!!errors.when} />
            </Field>
          </div>
          {errors.when && <p className="err-text" role="alert">{errors.when}</p>}
          <Field label={t.plans.attendees} htmlFor="pfPeople" hint={t.plans.attendeesHint} error={errors.people}>
            <div className={`tags-input pf-people ${errors.people ? "bad" : ""}`}>
              {d.people.map((p) => (
                <span key={p.user_id} className="tag">
                  <Avatar name={p.display_name} id={p.user_id} src={p.avatar_url} size={22} /> {p.display_name}
                  <button type="button" aria-label={t.plans.removePerson(p.display_name)} onClick={() => set("people", d.people.filter((x) => x.user_id !== p.user_id))}>
                    <Icon name="x" size={12} />
                  </button>
                </span>
              ))}
              <input id="pfPeople" placeholder={t.plans.attendeesPh} value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off"
                     onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} />
            </div>
          </Field>
          {q.trim() && results.length > 0 && (
            <div className="people-results">
              {results.map((u: UserBrief) => (
                <button key={u.user_id} type="button" onClick={() => { set("people", [...d.people, u]); setQ(""); }}>
                  <Avatar name={u.display_name} id={u.user_id} src={u.avatar_url} />
                  <span className="flex-1"><b>{u.display_name}</b> <small>{u.full_name} · {u.email}</small></span>
                </button>
              ))}
            </div>
          )}
          <Field label={t.plans.agenda} optional={t.plans.optional} htmlFor="pfAgenda">
            <textarea id="pfAgenda" className="input" rows={3} maxLength={2000} placeholder={t.plans.agendaPh} value={d.agenda} onChange={(e) => set("agenda", e.target.value)} />
          </Field>
          <Field label={t.plans.meet} optional={t.plans.optional} htmlFor="pfMeet" hint={t.plans.meetHint} error={errors.meet}>
            <Input id="pfMeet" type="url" inputMode="url" placeholder={t.plans.meetPh} value={d.meet} onChange={(e) => set("meet", e.target.value)} aria-invalid={!!errors.meet} />
          </Field>
          <p className="pf-note"><Icon name="bell" size={16} /> {t.plans.mailNote}</p>
        </Card>
        <aside className={`card pf-preview ${d.title && d.date ? "" : "is-empty"}`} aria-label={t.plans.preview}>
          <h2 className="sec-label">{t.plans.preview}</h2>
          {d.title && d.date ? (
            <div className="pf-invite">
              <small>{t.plans.previewFrom(me.display_name)}</small>
              <b>{d.title}</b>
              <span>{fmtLongDate(d.date)}{d.start ? ` · ${d.start}${d.end ? `–${d.end}` : ""}` : ""}{projectName ? ` · ${projectName}` : ""}</span>
              {d.people.length > 0 && (
                <span className="prow-avs">{d.people.slice(0, 8).map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} src={p.avatar_url} size={28} />)}</span>
              )}
              {d.agenda.trim() && <ol>{d.agenda.split("\n").map((x) => x.trim()).filter(Boolean).map((x, i) => <li key={i}>{x}</li>)}</ol>}
            </div>
          ) : <p className="hint">{t.plans.previewEmpty}</p>}
        </aside>
      </div>
    </form>
  );
}
