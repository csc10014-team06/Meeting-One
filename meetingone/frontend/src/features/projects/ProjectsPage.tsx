import { useState } from "react";
import { Link } from "react-router-dom";
import type { Meeting, Project } from "@/api/types";
import { useMeetings } from "@/api/meetings";
import { useProjects } from "@/api/work";
import { Avatar, Button, Chip, Empty, ErrorBox, Icon, Spinner } from "@/ui";
import { t } from "@/i18n";
import { statusInfo } from "@/features/meetings/common";
import { todayIso } from "@/lib/time";
import { ProjectForm } from "./ProjectForm";

/** v2 avs(): avatars side by side (not stacked). */
export function Avatars({ people, size = 26 }: { people: { user_id: number; display_name: string; avatar_url?: string | null }[]; size?: number }) {
  return (
    <span className="avs" title={people.map((p) => p.display_name).join(", ")}>
      {people.map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} src={p.avatar_url} size={size} />)}
    </span>
  );
}

function ProjectListRow({ p, index, meetings }: { p: Project; index: number; meetings: Meeting[] }) {
  const today = todayIso();
  const related = meetings.filter((m) => m.project?.project_id === p.project_id)
    .sort((a, b) => (a.meeting_date ?? "").localeCompare(b.meeting_date ?? ""));
  const next = related.find((m) => (m.meeting_date ?? "").slice(0, 10) >= today) ?? related.at(-1);
  const status = next ? statusInfo(next)[0] : p.stats.flagged ? t.projects.flags(p.stats.flagged) : "";
  const initials = p.name.split(/\s+/).map((part) => part[0]).slice(0, 2).join("").toUpperCase();
  return (
    <div className="project-list-row">
      <Link className="project-list-name" to={`/projects/${p.project_id}`}>
        <span className={`project-mark p${index % 5}`}>{initials}</span>
        <span><b>{p.name}</b><small>{p.my_role === "owner" ? t.nav2.roleOwner : t.nav2.roleMember} · {t.projects.peopleMeetings(p.members.length, p.stats.meetings)}</small></span>
      </Link>
      <span className="project-avatars"><Avatars people={p.members.slice(0, 4)} size={22} /></span>
      <span className="project-nextmeeting">
        {next ? <>
          <span className="project-date-mark">{next.meeting_date ? `T${Number(next.meeting_date.slice(8, 10))}` : "—"}<b>{next.meeting_date ? Number(next.meeting_date.slice(8, 10)) : "—"}</b></span>
          <span><b>{next.title || next.audio?.file_name || t.redesign.nextMeeting}</b><small>{next.meeting_date ?? t.redesign.noMeeting}</small></span>
        </> : <span><b>{t.redesign.noMeeting}</b><small>{t.home3.calendar}</small></span>}
      </span>
      {status ? <span className={`project-status ${p.stats.flagged ? "pink" : ""}`}>{status}</span> : <span />}
      <Link className="project-list-arrow" aria-label={`${t.redesign.openProject}: ${p.name}`} to={`/projects/${p.project_id}`}><Icon name="chevron-right" size={15} /></Link>
    </div>
  );
}

/** 12 · Projects (v2): my projects as cards, Active / Archived, create a project. */
export function ProjectsPage() {
  const [archived, setArchived] = useState(false);
  const [filter, setFilter] = useState<"all" | "owned" | "joined">("all");
  const [creating, setCreating] = useState(false);
  const q = useProjects(archived);
  const meetings = useMeetings(100);
  const source = [...(q.data?.items ?? [])].sort((a, b) => (b.stats.last_meeting_date ?? "").localeCompare(a.stats.last_meeting_date ?? "") || a.name.localeCompare(b.name));
  const list = source.filter((p) => filter === "all" || (filter === "owned" ? p.my_role === "owner" : p.my_role === "member"));
  const owned = source.filter((p) => p.my_role === "owner").length;
  const joined = source.filter((p) => p.my_role === "member").length;
  return (
    <div className="projects-page">
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.projects.title}</h1>
          <p>{t.projects.counts(q.data?.active ?? 0, q.data?.archived ?? 0)}</p>
        </div>
        <Button onClick={() => setCreating(true)}><Icon name="plus" size={16} /> {t.projects.newProject}</Button>
      </header>
      <div className="project-filters" role="group" aria-label={t.projects.filter}>
        <Chip pressed={!archived && filter === "all"} onClick={() => { setArchived(false); setFilter("all"); }}>{t.redesign.all}<span className="filter-count">{q.data?.active ?? 0}</span></Chip>
        <Chip pressed={!archived && filter === "owned"} onClick={() => { setArchived(false); setFilter("owned"); }}>{t.redesign.owned}<span className="filter-count">{owned}</span></Chip>
        <Chip pressed={!archived && filter === "joined"} onClick={() => { setArchived(false); setFilter("joined"); }}>{t.redesign.joined}<span className="filter-count">{joined}</span></Chip>
      </div>
      {q.isLoading || meetings.isLoading ? <Spinner label={t.common.loading} />
        : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : meetings.isError ? <ErrorBox error={meetings.error} onRetry={() => meetings.refetch()} />
        : list.length ? <div className="project-table">{list.map((p, i) => <ProjectListRow key={p.project_id} p={p} index={i} meetings={meetings.data?.items ?? []} />)}</div>
        : <div className="card empty">
            {archived ? <Empty title={t.projects.noneArchived}>{t.projects.noneArchivedSub}</Empty> : <Empty title={t.projects.none}>{t.projects.noneSub}</Empty>}
          </div>}
      <button type="button" className="archive-toggle" aria-expanded={archived} onClick={() => { setArchived((v) => !v); setFilter("all"); }}>
        <Icon name={archived ? "chevron-down" : "chevron-right"} size={14} /> {t.projects.archived} ({q.data?.archived ?? 0})
      </button>
      {creating && <ProjectForm onClose={() => setCreating(false)} />}
    </div>
  );
}
