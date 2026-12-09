import type { ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useLogout } from "@/api/auth";
import { useHealth } from "@/api/meetings";
import { useFlags, useMyTasks, useProjects } from "@/api/work";
import { SearchBox } from "@/features/search/SearchBox";
import { Avatar, Icon, Logo, Menu } from "@/ui";
import { t } from "@/i18n";
import { useUser } from "./AuthProvider";
import { Bell } from "./Bell";
import { ViewAsPill } from "./DemoViewAs";
import { setViewAs, useViewAs } from "./viewAs";

// v3 sidebar ("Tinh gọn"): a dark "New meeting" button, then Home · Projects · Tasks · Flags to resolve (hosts), the
// project list, and at the bottom "Help & FAQ" plus the user card whose ⋯ menu holds Profile and Sign out.
const NAV: [string, string, string][] = [
  ["/", "home", t.nav.home],
  ["/projects", "folder", t.nav2.projects],
  ["/tasks", "check-square", t.v3.tasks],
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
  const flags = useFlags();
  const nFlags = flags.data?.items.length ?? 0;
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
        <Link to="/meetings/new" className="side-cta"><Icon name="plus" size={15} /> {t.nav.newMeeting}</Link>
        <SearchBox />
        <nav className="nav">
          {NAV.map(([to, icon, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
              <span className="nav-icon"><Icon name={icon} size={16} /></span>
              <span className="nav-label">{label}</span>
              {to === "/tasks" && open > 0 && <span className="count-badge" aria-label={`${open}`}>{open}</span>}
            </NavLink>
          ))}
          {view === "host" && (
            <NavLink to="/flags" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
              <span className="nav-icon"><Icon name="flag" size={16} /></span>
              <span className="nav-label">{t.nav2.flags}</span>
              {nFlags > 0 && <span className="count-badge hot" aria-label={`${nFlags}`}>{nFlags}</span>}
            </NavLink>
          )}
        </nav>
        {sidebarExtra}
        <div className="sidebar-foot">
          {/* the role preview lives in Profile and the account ⋯ menu; the sidebar only reminds while it is on */}
          <ViewAsPill />
          <NavLink to="/help" className={({ isActive }) => `help-link ${isActive ? "active" : ""}`}>
            <Icon name="help" size={15} /> {t.v3.help}
          </NavLink>
          <div className={`user-card ${pathname.startsWith("/profile") ? "active" : ""}`}>
            <Link to="/profile" className="user-card-link" title={t.nav.profile} aria-label={`${t.nav.profile}: ${user.display_name}`}>
              <Avatar name={user.display_name} id={user.user_id} src={user.avatar_url} />
              <div className="user-meta">
                <div className="user-name">{user.display_name}</div>
                <div className="user-role" title={user.email}>{view === "host" ? (owner ? t.nav2.roleOwner : t.nav2.roleHost) : t.nav2.roleMember}</div>
              </div>
            </Link>
            <Menu label={t.v3.account} align="up" items={[
              { label: t.nav.profile, onSelect: () => nav("/profile") },
              { label: t.profile.voice, onSelect: () => nav("/profile/voice") },
              { label: view === "host" ? t.demo.asParticipant : t.demo.asHost, onSelect: () => setViewAs(view === "host" ? "participant" : "host") },
              { label: t.common.signOut, danger: true, onSelect: () => logout.mutate(undefined, { onSettled: () => nav("/login") }) },
            ]} />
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
