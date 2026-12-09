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

/** v2 avs(): avatars side by side (not stacked). */
export function Avatars({ people, size = 26 }: { people: { user_id: number; display_name: string; avatar_url?: string | null }[]; size?: number }) {
  return (
    <span className="avs" title={people.map((p) => p.display_name).join(", ")}>
      {people.map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} src={p.avatar_url} size={size} />)}
    </span>
  );
}

// project dot colours, same order as the sidebar list
const DOTS = ["d-info", "d-success", "d-warning", "d-rec", "d-neutral"];

/** v3 (Figma 12): dot + name, members · meetings, progress "x/y done", avatars; flags and archived as pills. */
function ProjectCard({ p, i }: { p: Project; i: number }) {
  const st = p.stats;
  return (
    <Link className="card pcard" to={`/projects/${p.project_id}`}>
      <div className="pc-top">
        <h3><i className={`sdot ${DOTS[i % DOTS.length]}`} aria-hidden="true" />{p.name}</h3>
        <span className="desc">
          {t.projects.peopleMeetings(p.members.length, st.meetings)}
          {st.last_meeting_date ? ` · ${t.projects.lastMeeting(fmtShort(st.last_meeting_date))}` : ""}
        </span>
      </div>
      <span className="pc-prog">
        <span className="pc-prog-row"><span>{t.project.progress}</span><span>{t.project.doneOf(st.done, st.tasks)}</span></span>
        <Pbar pct={st.progress} />
      </span>
      <span className="pc-foot">
        <Avatars people={p.members} size={22} />
        {(st.flagged > 0 || p.archived) && (
          <span className="chips">
            {st.flagged > 0 && <Pill tone="danger">{t.projects.flags(st.flagged)}</Pill>}
            {p.archived && <Pill>{t.projects.archivedPill}</Pill>}
          </span>
        )}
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
        : list.length ? <div className="grid3c">{list.map((p, i) => <ProjectCard key={p.project_id} p={p} i={i} />)}</div>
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
