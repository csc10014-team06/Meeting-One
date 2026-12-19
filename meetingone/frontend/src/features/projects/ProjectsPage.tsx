import { useState } from "react";
import { Link } from "react-router-dom";
import type { Project } from "@/api/types";
import { useProjects } from "@/api/work";
import { fmtDate } from "@/lib/time";
import { Avatar, Button, Empty, ErrorBox, Icon, Spinner } from "@/ui";
import { initials } from "@/ui/Avatar";
import { projectTone } from "@/features/meetings/HomePage";
import { t } from "@/i18n";
import { ProjectForm } from "./ProjectForm";

/** v2 avs(): avatars side by side (not stacked). */
export function Avatars({ people, size = 26 }: { people: { user_id: number; display_name: string; avatar_url?: string | null }[]; size?: number }) {
  return (
    <span className="avs" title={people.map((p) => p.display_name).join(", ")}>
      {people.map((p) => <Avatar key={p.user_id} name={p.display_name} id={p.user_id} src={p.avatar_url} size={size} />)}
    </span>
  );
}

/** Figma "Projects / Default" row: tinted initials, name + "role · people · meetings", member faces, the last meeting
 *  as a date tile, flags, and the chevron tile. The whole row opens the project. */
function ProjectRow({ p }: { p: Project }) {
  const st = p.stats;
  const last = st.last_meeting_date;
  return (
    <Link className={`card prow tone-${projectTone(p.project_id)}`} to={`/projects/${p.project_id}`} aria-label={t.fig.open(p.name)}>
      <span className="hp-av" aria-hidden="true">{initials(p.name)}</span>
      <span className="prow-name">
        <b>{p.name}</b>
        <small>{p.my_role === "owner" ? t.fig.roleOwner : t.fig.roleMember} · {t.fig.people(p.members.length)} · {t.fig.meetingsN(st.meetings)}</small>
      </span>
      <span className="prow-avs" aria-hidden="true">
        {p.members.slice(0, 4).map((m) => <Avatar key={m.user_id} name={m.display_name} id={m.user_id} src={m.avatar_url} size={24} />)}
      </span>
      <span className="prow-next">
        {last ? (
          <span className="dt"><small>{t.fig.monthShort(Number(last.slice(5, 7)))}</small><b>{Number(last.slice(8, 10))}</b></span>
        ) : <span className="dt none">{t.fig.noMeetingYet}</span>}
        <span className="prow-nt">
          <b>{last ? t.fig.lastMeetingLbl : t.fig.noMeetingYet}</b>
          <small>{last ? fmtDate(last) : t.fig.noMeetingSub}</small>
        </span>
      </span>
      <span className="prow-chip">
        {st.flagged > 0 && <span className="pill p-danger">{t.projects.flags(st.flagged)}</span>}
        {p.archived && <span className="pill p-neutral">{t.projects.archivedPill}</span>}
      </span>
      <span className="chev-tile" aria-hidden="true"><Icon name="chevron-right" size={20} /></span>
    </Link>
  );
}

type Tab = "all" | "owned" | "joined";

/** 12 · Projects (Figma v3 "Projects / Default"): All / I own / I joined, one row per project, the archived ones
 *  folded at the bottom; "New project" top right. */
export function ProjectsPage() {
  const [tab, setTab] = useState<Tab>("all");
  const [showArchived, setShowArchived] = useState(false);
  const [creating, setCreating] = useState(false);
  const q = useProjects(false);
  const qa = useProjects(true);
  const all = q.data?.items ?? [];
  const owned = all.filter((p) => p.my_role === "owner");
  const list = tab === "owned" ? owned : tab === "joined" ? all.filter((p) => p.my_role !== "owner") : all;
  const archived = qa.data?.items ?? [];
  const tabs: [Tab, string, number][] = [["all", t.fig.tabAll, all.length], ["owned", t.fig.tabOwned, owned.length], ["joined", t.fig.tabJoined, all.length - owned.length]];
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.projects.title}</h1>
          <p>{t.fig.projSub}</p>
        </div>
        <Button variant="outline" onClick={() => setCreating(true)}><Icon name="plus" size={18} /> {t.fig.createProject}</Button>
      </header>
      <div className="segmented" role="group" aria-label={t.projects.filter}>
        {tabs.map(([k, label, n]) => (
          <button key={k} type="button" aria-pressed={tab === k} onClick={() => setTab(k)}>{label} <span className="n">{n}</span></button>
        ))}
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} />
        : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : list.length ? <div className="prows">{list.map((p) => <ProjectRow key={p.project_id} p={p} />)}</div>
        : (
          <div className="card empty">
            {all.length && tab === "owned" ? <Empty title={t.fig.noneOwned}>{t.fig.noneOwnedSub}</Empty>
              : all.length && tab === "joined" ? <Empty title={t.fig.noneJoined}>{t.fig.noneJoinedSub}</Empty>
              : <Empty title={t.projects.none}>{t.projects.noneSub}</Empty>}
            <Button variant="outline" onClick={() => setCreating(true)}><Icon name="plus" size={18} /> {t.fig.createProject}</Button>
          </div>
        )}
      {archived.length > 0 && (
        <div className="archived-fold">
          <button type="button" className="fold-btn" aria-expanded={showArchived} onClick={() => setShowArchived((s) => !s)}>
            <Icon name="archive" size={16} /> {t.fig.archivedN(archived.length)} <Icon name={showArchived ? "chevron-up" : "chevron-down"} size={14} />
          </button>
          {showArchived && <div className="prows">{archived.map((p) => <ProjectRow key={p.project_id} p={p} />)}</div>}
        </div>
      )}
      {creating && <ProjectForm onClose={() => setCreating(false)} />}
    </>
  );
}
