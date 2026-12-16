import type { ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useLogout } from "@/api/auth";
import { useHealth } from "@/api/meetings";
import { useFlags, useProjects } from "@/api/work";
import { SearchBox } from "@/features/search/SearchBox";
import { Avatar, Icon, Logo, Menu } from "@/ui";
import { t } from "@/i18n";
import { useUser } from "./AuthProvider";
import { Bell } from "./Bell";
import { setViewAs, useViewAs } from "./viewAs";

// Shared navigation and top search from the current MeetingOne redesign.
const NAV: [string, string, string][] = [
  ["/", "home", t.nav.home],
  ["/projects", "folder", t.nav2.projects],
  ["/meetings", "calendar", t.home3.calendar],
  ["/tasks", "check-square", t.v3.tasks],
];

export function AppShell({ children, sidebarExtra, player }: { children?: ReactNode; sidebarExtra?: ReactNode; player?: ReactNode }) {
  const user = useUser();
  const logout = useLogout();
  const nav = useNavigate();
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
        <div className="brand-row">
          <Link to="/" className="brand" aria-label={t.app}>
            <Logo />
            <span className="brand-name">{t.app}</span>
          </Link>
        </div>
        <div className="side-actions">
          <Link to="/meetings/new" className="side-cta"><Icon name="plus" size={15} /> {t.redesign.newMeeting}</Link>
          <Link to="/meetings/new?mode=upload" className="side-upload"><Icon name="upload" size={15} /> {t.redesign.upload}</Link>
        </div>
        <div className="nav-section">
          <div className="section-label">{t.redesign.common}</div>
          <nav className="nav">
            {NAV.map(([to, icon, label]) => (
              <NavLink key={to} to={to} end={to === "/" || to === "/meetings"} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
                <span className="nav-icon"><Icon name={icon} size={16} /></span>
                <span className="nav-label">{label}</span>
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
        </div>
        {sidebarExtra}
        <div className="sidebar-foot">
          {/* the role preview lives in Profile and the account ⋯ menu */}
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
        <header className="app-topbar">
          <button type="button" className="top-search-icon" aria-label={t.redesign.searchPlaceholder}
                  onClick={() => document.querySelector<HTMLInputElement>(".app-topbar input.search")?.focus()}>
            <Icon name="search" size={17} />
          </button>
          <SearchBox />
          <Bell />
          <Link className="top-settings" to="/profile" aria-label={t.nav.profile}><Icon name="settings" size={18} /></Link>
        </header>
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
