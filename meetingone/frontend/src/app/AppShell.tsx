import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useLogout } from "@/api/auth";
import { useHealth } from "@/api/meetings";
import { useFlags, useProjects } from "@/api/work";
import { SearchBox } from "@/features/search/SearchBox";
import { Avatar, Icon, Menu } from "@/ui";
import { t } from "@/i18n";
import logoUrl from "@/assets/logo.svg";
import { useUser } from "./AuthProvider";
import { Bell } from "./Bell";
import { setViewAs, useViewAs } from "./viewAs";

// Figma v3 ("Redesign Tinh Gọn", Home S2 - Default): a white sidebar card (logo, the two pill actions, "General" nav,
// pinned projects, the user card at the bottom) and a top bar over the page (search pill, bell, settings).
// Below 820 px the sidebar becomes a drawer opened from the mobile top bar (S9 - Mobile Navigation).
const NAV: [string, string, string][] = [
  ["/", "home", t.nav.home],
  ["/projects", "folder", t.nav2.projects],
  ["/plans", "calendar", t.plans.calendar],
  ["/tasks", "check-square", t.fig.myTasks],
];

const MOBILE = "(max-width: 820px)";

/** True below the mobile breakpoint, where the sidebar is a drawer. */
function useMobile(): boolean {
  const [on, setOn] = useState(() => typeof window !== "undefined" && !!window.matchMedia?.(MOBILE).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(MOBILE);
    if (!mq) return;
    const sync = () => setOn(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);
  return on;
}

function Brand() {
  return (
    <Link to="/" className="brand" aria-label={t.app}>
      <img src={logoUrl} width={32} height={32} alt="" />
      <span className="brand-name">{t.app}</span>
    </Link>
  );
}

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
  const [drawer, setDrawer] = useState(false);
  const mobile = useMobile();
  const aside = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // a closed drawer is only pushed off screen: make it inert so Tab and screen readers skip its links
  useEffect(() => {
    const el = aside.current;
    if (!el) return;
    if (mobile && !drawer) el.setAttribute("inert", "");
    else el.removeAttribute("inert");
  }, [mobile, drawer]);
  // opening moves focus into the drawer; closing gives it back to the menu button
  useEffect(() => {
    // the first item a person can see (the logo row is hidden in the drawer)
    if (drawer) {
      const items = [...(aside.current?.querySelectorAll<HTMLElement>("a[href], button") ?? [])];
      (items.find((x) => x.getClientRects().length > 0) ?? items[0])?.focus(); // no layout (tests): the first one
    }
    else if (wasOpen.current) toggle.current?.focus();
    wasOpen.current = drawer;
  }, [drawer]);
  // a page change closes the mobile drawer
  useEffect(() => setDrawer(false), [pathname]);
  useEffect(() => {
    if (!drawer) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [drawer]);
  const item = ({ isActive }: { isActive: boolean }) => `nav-item ${isActive ? "active" : ""}`;
  return (
    <div className={`app ${drawer ? "drawer-open" : ""}`}>
      <header className="m-topbar">
        <button ref={toggle} type="button" className="menu-toggle" aria-label={drawer ? t.fig.closeMenu : t.fig.openMenu} aria-expanded={drawer}
                aria-controls="app-sidebar" onClick={() => setDrawer((d) => !d)}>
          <Icon name={drawer ? "x" : "menu"} size={22} />
        </button>
        <Brand />
        <Bell />
      </header>
      <button type="button" className="drawer-scrim" aria-label={t.fig.closeMenu} tabIndex={-1} onClick={() => setDrawer(false)} />
      <aside ref={aside} id="app-sidebar" className="sidebar" aria-label={t.a11y.nav}>
        <div className="brand-row"><Brand /></div>
        <Link to="/plans/new" className="side-cta"><Icon name="plus" size={18} /> {t.plans.schedule}</Link>
        <Link to="/meetings/new" className="side-cta soft"><Icon name="upload-arrow" size={18} /> {t.fig.upload}</Link>
        <nav className="nav">
          <div className="nav-group">{t.fig.general}</div>
          {NAV.map(([to, icon, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={item}>
              <span className="nav-icon"><Icon name={icon} size={18} /></span>
              <span className="nav-label">{label}</span>
              {to === "/tasks" && <span className="nav-tag">{t.trello.badge}</span>}
            </NavLink>
          ))}
          {view === "host" && (
            <NavLink to="/flags" className={item}>
              <span className="nav-icon"><Icon name="flag" size={18} /></span>
              <span className="nav-label">{t.fig.flags}</span>
              {nFlags > 0 && <span className="count-badge hot" aria-label={`${nFlags}`}>{nFlags}</span>}
            </NavLink>
          )}
        </nav>
        {sidebarExtra}
        <div className="sidebar-foot">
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
          <div className="topbar">
            <Link to="/search" className="round-dark search-tile" aria-label={t.search.title}><Icon name="search" size={18} /></Link>
            <SearchBox />
            <Bell />
            <Link to="/profile" className="round-dark settings" aria-label={t.fig.settings} title={t.fig.settings}><Icon name="settings" size={18} /></Link>
          </div>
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
