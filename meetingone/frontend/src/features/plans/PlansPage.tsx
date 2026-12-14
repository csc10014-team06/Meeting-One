import { useState } from "react";
import { useUserSearch } from "@/api/auth";
import { ApiError } from "@/api/client";
import { useCancelPlan, useCreatePlan, usePlans } from "@/api/plans";
import type { MeetingPlan, UserBrief } from "@/api/types";
import { useProjects } from "@/api/work";
import { useUser } from "@/app/AuthProvider";
import { Avatar, Button, Card, ErrorBox, Field, Icon, Input, Select, Spinner } from "@/ui";
import { t } from "@/i18n";
import { pt } from "./planStrings";

const show = (iso: string) => iso.replace("T", " ");
const pad = (n: number) => String(n).padStart(2, "0");
/** "2026-12-20T20:00" -> "2026-12-20T21:00" (local time, no time-zone conversion). */
function plusHour(v: string): string {
  const d = new Date(v);
  d.setHours(d.getHours() + 1);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function PlanRow({ plan, onCancel, busy }: { plan: MeetingPlan; onCancel: () => void; busy: boolean }) {
  return (
    <li className="card box" style={{ marginBottom: 10 }}>
      <div className="row-between">
        <h3 style={{ margin: 0 }}>{plan.title}</h3>
        <span className="hint">{show(plan.starts_at)} → {show(plan.ends_at).slice(11)}</span>
      </div>
      {plan.project && <span className="pill p-info">{plan.project.name}</span>}
      {plan.agenda && <p className="hint" style={{ whiteSpace: "pre-wrap" }}>{plan.agenda}</p>}
      <div className="chips">
        {plan.attendees.map((a) => (
          <span key={a.user_id} className="person-chip"><Avatar name={a.display_name} id={a.user_id} src={a.avatar_url} size={22} /> {a.display_name}</span>
        ))}
      </div>
      <div className="row-between" style={{ marginTop: 8 }}>
        <span>
          {plan.meet_url ? <a className="lnk" href={plan.meet_url} target="_blank" rel="noreferrer">{pt.joinMeet}</a>
            : <span className="hint">{plan.meet_state === "failed" ? pt.meetFailed : pt.noMeet}</span>}
        </span>
        {plan.my_role === "organizer" && (
          <Button variant="outline" size="sm" busy={busy} onClick={() => { if (window.confirm(pt.confirmCancel)) onCancel(); }}>{pt.cancel}</Button>
        )}
      </div>
    </li>
  );
}

/** Plan a meeting (D20/D21): form for POST /meeting-plans and the list from GET /meeting-plans. Quick version, no edit
 *  (PATCH) screen yet: the organiser can cancel and plan again. */
export function PlansPage() {
  const me = useUser();
  const plans = usePlans();
  const create = useCreatePlan();
  const cancel = useCancelPlan();
  const projects = useProjects(false);
  const [title, setTitle] = useState("");
  const [agenda, setAgenda] = useState("");
  const [project, setProject] = useState("");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const [meetUrl, setMeetUrl] = useState("");
  const [people, setPeople] = useState<UserBrief[]>([]);
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const search = useUserSearch(q);
  const results = (search.data ?? []).filter((u) => u.user_id !== me.user_id && !people.some((p) => p.user_id === u.user_id));
  const projectOptions = (projects.data?.items ?? []).map((p) => ({ value: String(p.project_id), label: p.name }));

  const chooseProject = (v: string) => {
    setProject(v);
    const p = projects.data?.items.find((x) => String(x.project_id) === v);
    if (p) setPeople(p.members.filter((x) => x.user_id !== me.user_id));
  };
  // datetime-local gives YYYY-MM-DDTHH:MM, the format the server wants; an empty end follows the start by one hour
  const onStart = (v: string) => {
    setStarts(v);
    if (v && !ends) setEnds(plusHour(v));
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setOk(false);
    const bad = !title.trim() ? pt.needName : !starts || !ends ? pt.needTimes : people.length === 0 ? pt.needAttendee : null;
    if (bad) return setErr(bad);
    setErr(null);
    create.mutate(
      { title: title.trim(), agenda: agenda.trim() || null, project_id: project ? Number(project) : null, starts_at: starts, ends_at: ends,
        attendee_ids: people.map((p) => p.user_id), meet_url: meetUrl.trim() || null },
      {
        onSuccess: () => { setOk(true); setTitle(""); setAgenda(""); setStarts(""); setEnds(""); setMeetUrl(""); setPeople([]); setProject(""); },
        onError: (x) => setErr(x instanceof ApiError ? x.message : t.common.networkError),
      },
    );
  };

  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{pt.title}</h1>
          <p className="lead">{pt.sub}</p>
        </div>
      </header>
      <div className="nm-grid">
        <div className="nm-col">
          <form className="form-col" noValidate onSubmit={submit}>
            <Card className="form-card">
              <h3>{pt.formTitle}</h3>
              <Field label={pt.name} htmlFor="plTitle">
                <Input id="plTitle" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
              </Field>
              <Field label={pt.agenda} optional={pt.optional} htmlFor="plAgenda">
                <textarea id="plAgenda" className="input" rows={3} maxLength={2000} value={agenda} onChange={(e) => setAgenda(e.target.value)} />
              </Field>
              <Field label={pt.project} optional={pt.optional} htmlFor="plProject">
                <Select id="plProject" className="input-sel" aria-label={pt.project} value={project} onChange={chooseProject}
                        emptyLabel={pt.noProject} options={projectOptions} />
              </Field>
              <div className="grid2">
                <Field label={pt.starts} htmlFor="plStart"><Input id="plStart" type="datetime-local" value={starts} onChange={(e) => onStart(e.target.value)} /></Field>
                <Field label={pt.ends} htmlFor="plEnd"><Input id="plEnd" type="datetime-local" value={ends} onChange={(e) => setEnds(e.target.value)} /></Field>
              </div>
              <span className="hint">{pt.tzHint}</span>
            </Card>

            <Card className="form-card">
              <h3>{pt.people}</h3>
              <span className="hint">{pt.peopleHint}</span>
              <Input aria-label={pt.peopleSearch} placeholder={pt.peopleSearch} value={q} onChange={(e) => setQ(e.target.value)}
                     onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} />
              {q.trim() && results.length > 0 && (
                <div className="people-results">
                  {results.map((u) => (
                    <button key={u.user_id} type="button" onClick={() => { setPeople([...people, u]); setQ(""); }}>
                      <Avatar name={u.display_name} id={u.user_id} src={u.avatar_url} />
                      <span className="flex-1"><b>{u.display_name}</b> <small>{u.full_name} · {u.email}</small></span>
                    </button>
                  ))}
                </div>
              )}
              <div className="chips">
                <span className="person-chip"><Avatar name={me.display_name} id={me.user_id} src={me.avatar_url} size={24} /> {me.display_name} <span className="hint">· {pt.host}</span></span>
                {people.map((p) => (
                  <span key={p.user_id} className="person-chip">
                    <Avatar name={p.display_name} id={p.user_id} src={p.avatar_url} size={24} /> {p.display_name}
                    <button type="button" className="x" aria-label={pt.remove(p.display_name)} onClick={() => setPeople(people.filter((x) => x.user_id !== p.user_id))}>
                      <Icon name="x" size={10} />
                    </button>
                  </span>
                ))}
              </div>
              <Field label={pt.meetUrl} optional={pt.optional} hint={pt.meetHint} htmlFor="plMeet">
                <Input id="plMeet" placeholder="https://meet.google.com/..." value={meetUrl} onChange={(e) => setMeetUrl(e.target.value)} />
              </Field>
            </Card>

            <div className="form-foot">
              {err && <p className="err-text" role="alert">{err}</p>}
              {ok && <p className="hint" role="status">{pt.created}</p>}
              <Button type="submit" busy={create.isPending}>{pt.submit}</Button>
            </div>
          </form>
        </div>

        <div className="nm-col nm-side">
          <h2>{pt.upcoming}</h2>
          {plans.isLoading ? <Spinner label={pt.loading} />
            : plans.isError ? <ErrorBox error={plans.error} onRetry={() => plans.refetch()} />
            : (plans.data ?? []).length === 0 ? <p className="hint">{pt.none}</p>
            : <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {plans.data!.map((p) => (
                  <PlanRow key={p.plan_id} plan={p} busy={cancel.isPending && cancel.variables === p.plan_id} onCancel={() => cancel.mutate(p.plan_id)} />
                ))}
              </ul>}
        </div>
      </div>
    </>
  );
}
