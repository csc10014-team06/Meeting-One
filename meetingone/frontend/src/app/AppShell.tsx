import type { ReactNode } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useLogout } from "@/api/auth";
import { useHealth } from "@/api/meetings";
import { useMyTasks } from "@/api/tasks";
import { Avatar, Icon, LangSwitch, Logo } from "@/ui";
import { t } from "@/i18n";
import { useUser } from "./AuthProvider";
import { DemoViewAs } from "./DemoViewAs";

const NAV: [string, string, string][] = [
  ["/", "home", t.nav.home],
  ["/tasks", "kanban", t.nav.myTasks],
  ["/meetings/new", "mic", t.nav.newMeeting],
  ["/profile", "user", t.nav.profile],
];

export function AppShell({ children, sidebarExtra, player }: { children?: ReactNode; sidebarExtra?: ReactNode; player?: ReactNode }) {
  const user = useUser();
  const logout = useLogout();
  const nav = useNavigate();
  const mine = useMyTasks();
  const open = (mine.data ?? []).filter((x) => x.work_status !== "done").length;
  const health = useHealth();
  return (
    <div className="app">
      <aside className="sidebar" aria-label={t.a11y.nav}>
        {/* v2 brand row: the language switch sits where the prototype has its notification bell; the bottom-left
            corner stays as in v2 (the prototype's "Demo · view as" box is a click-through device, not app UI) */}
        <div className="brand-row">
          <Link to="/" className="brand">
            <Logo size={32} />
            <span className="brand-name">{t.app}</span>
          </Link>
          <LangSwitch compact />
        </div>
        <nav className="nav">
          {NAV.map(([to, icon, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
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
              <div className="user-role">{user.email}</div>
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
