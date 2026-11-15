import { useState } from "react";
import { Link } from "react-router-dom";
import type { Project } from "@/api/types";
import { useProjects } from "@/api/work";
import { fmtShort } from "@/lib/time";
import { Avatar, Button, Chip, Empty, ErrorBox, Icon, Pill, Spinner } from "@/ui";
import { t } from "@/i18n";
import { ProjectForm } from "./ProjectForm";

export function Pbar({ pct, blue }: { pct: number; blue?: boolean }) {
  return <span className={`pbar ${blue ? "blue" : ""}`}><i style={{ width: `${Math.round(pct * 100)}%` }} /></span>;
}

export function Avatars({ people, size = 26, max = 6 }: { people: { user_id: number; display_name: string }[]; size?: number; max?: number }) {
  return (
    <span className="stack" title={people.map((p) => p.display_name).join(", ")}>
      {people.slice(0, max).map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} size={size} />)}
      {people.length > max && <span className="avatar av-none" style={{ width: size, height: size }}>+{people.length - max}</span>}
    </span>
  );
}

function ProjectCard({ p }: { p: Project }) {
  const st = p.stats;
  return (
    <Link className="card pcard" to={`/projects/${p.project_id}`}>
      <div>
        <h3>{p.name}</h3>
        <span className="desc">{p.description ?? ""}{p.start_date ? ` · ${fmtShort(p.start_date)} – ${fmtShort(p.end_date)}` : ""}</span>
      </div>
      <Avatars people={p.members} />
      <span className="prow"><Pbar pct={st.progress} /> {Math.round(st.progress * 100)}%</span>
      <b style={{ fontSize: 13 }}>{t.projects.meetingsTasks(st.meetings, st.tasks)}</b>
      <span className="chips">
        <Pill>{t.projects.open(st.open)}</Pill>
        {st.flagged > 0 && <Pill tone="danger">{t.projects.flags(st.flagged)}</Pill>}
        {p.archived && <Pill>{t.projects.archivedPill}</Pill>}
      </span>
      <span className="foot">
        <span>{st.last_meeting_date ? t.projects.lastMeeting(fmtShort(st.last_meeting_date)) : t.projects.noMeetings}</span>
        <b>{t.projects.openLink}</b>
      </span>
    </Link>
  );
}

/** 12 · Projects (v2): my projects as cards, Active / Archived, create a project. */
export function ProjectsPage() {
  const [archived, setArchived] = useState(false);
  const [creating, setCreating] = useState(false);
  const q = useProjects(archived);
  const list = q.data?.items ?? [];
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.projects.title}</h1>
          <p>{t.projects.counts(q.data?.active ?? 0, q.data?.archived ?? 0)}</p>
        </div>
        <Button onClick={() => setCreating(true)}><Icon name="plus" size={16} /> {t.projects.newProject}</Button>
      </header>
      <div className="chips" role="group" aria-label={t.projects.filter}>
        <Chip pressed={!archived} onClick={() => setArchived(false)}>{t.projects.active}</Chip>
        <Chip pressed={archived} onClick={() => setArchived(true)}>{t.projects.archived}</Chip>
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} />
        : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : list.length ? <div className="grid3c">{list.map((p) => <ProjectCard key={p.project_id} p={p} />)}</div>
        : <div className="card empty">
            {archived ? <Empty title={t.projects.noneArchived}>{t.projects.noneArchivedSub}</Empty> : <Empty title={t.projects.none}>{t.projects.noneSub}</Empty>}
          </div>}
      {!archived && (
        <button className="dashed-card" type="button" onClick={() => setCreating(true)}>
          <b>{t.projects.createCard}</b>
          <span>{t.projects.createCardSub}</span>
        </button>
      )}
      {creating && <ProjectForm onClose={() => setCreating(false)} />}
    </>
  );
}
