import type { ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useLogout } from "@/api/auth";
import { useHealth } from "@/api/meetings";
import { useMyTasks, useProjects } from "@/api/work";
import { SearchBox } from "@/features/search/SearchBox";
import { Avatar, Icon, Logo } from "@/ui";
import { t } from "@/i18n";
import { useUser } from "./AuthProvider";
import { Bell } from "./Bell";
import { DemoViewAs } from "./DemoViewAs";
import { useViewAs } from "./viewAs";

// v2 sidebar: Home · Projects · Task manager · New meeting · Profile ("Flags to resolve" shows for hosts with flags)
const NAV: [string, string, string][] = [
  ["/", "home", t.nav.home],
  ["/projects", "folder", t.nav2.projects],
  ["/tasks", "kanban", t.nav2.taskManager],
  ["/meetings/new", "mic", t.nav.newMeeting],
  ["/profile", "user", t.nav.profile],
];

export function AppShell({ children, sidebarExtra, player }: { children?: ReactNode; sidebarExtra?: ReactNode; player?: ReactNode }) {
  const user = useUser();
  const logout = useLogout();
  const nav = useNavigate();
  const mine = useMyTasks();
  const counts = mine.data?.counts;
  const open = counts ? counts.todo + counts.in_progress : 0;
  const view = useViewAs();
  const projects = useProjects(false);
  const owner = (projects.data?.items ?? []).some((p) => p.my_role === "owner");
  const { pathname } = useLocation();
  const health = useHealth();
  return (
    <div className="app">
      <aside className="sidebar" aria-label={t.a11y.nav}>
        {/* v2 brand row: logo + notification bell (the language switch is on the Profile and sign-in pages) */}
        <div className="brand-row">
          <Link to="/" className="brand" aria-label={t.app}>
            <Logo size={36} />
            <span className="brand-name">{t.app}</span>
          </Link>
          <Bell />
        </div>
        <SearchBox />
        <nav className="nav">
          {NAV.map(([to, icon, label]) => (
            <NavLink key={to} to={to} end={to === "/"}
                     className={({ isActive }) => `nav-item ${isActive || (to === "/projects" && pathname === "/flags") ? "active" : ""}`}>
              <span className="nav-icon"><Icon name={icon} size={14} /></span>
              <span className="nav-label">{label}</span>
              {to === "/tasks" && open > 0 && <span className="count-badge" aria-label={`${open}`}>{open}</span>}
            </NavLink>
          ))}

        </nav>
        {sidebarExtra}
        <div className="sidebar-foot">
          <DemoViewAs />
          <div className="user-card">
            <Avatar name={user.display_name} id={user.user_id} />
            <div className="user-meta">
              <div className="user-name">{user.display_name}</div>
              <div className="user-role" title={user.email}>{view === "host" ? (owner ? t.nav2.roleOwner : t.nav2.roleHost) : t.nav2.roleMember}</div>
            </div>
            <button
              type="button"
              className="icon-btn"
              title={t.common.signOut}
              aria-label={t.common.signOut}
              onClick={() => logout.mutate(undefined, { onSettled: () => nav("/login") })}
            >
              <Icon name="logout" size={14} />
            </button>
          </div>
        </div>
      </aside>
      <main className="main">
        <div className="content">
          {health.data?.pipeline === "fake" && (
            <div className="banner warn fake-banner" role="status" title={health.data.pipeline_reason}>
              <Icon name="warn" size={16} /> {t.common.fakeBanner}
            </div>
          )}
          {children ?? <Outlet />}
        </div>
        {player}
      </main>
    </div>
  );
}
