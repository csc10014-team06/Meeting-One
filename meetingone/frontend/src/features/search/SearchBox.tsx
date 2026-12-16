// OWNER: the Search member. Sidebar search box (slot added by the contract PR in AppShell).
import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { t } from "@/i18n";

export function SearchBox() {
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const urlQ = pathname === "/search" ? (params.get("q") ?? "") : "";
  const [q, setQ] = useState(urlQ);
  const nav = useNavigate();

  useEffect(() => {
    if (pathname === "/search") setQ(urlQ);
  }, [pathname, urlQ]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = q.trim();
    if (trimmed.length >= 2) nav(`/search?q=${encodeURIComponent(trimmed)}`);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      setQ("");
    }
  };

  return (
    <form role="search" onSubmit={submit} className="app-search">
      <input
        className="search"
        type="search"
        maxLength={200}
        placeholder={t.redesign.searchPlaceholder}
        aria-label={t.redesign.searchPlaceholder}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={onKeyDown}
      />
      <fieldset className="search-scopes">
        <legend>{t.redesign.scopeLabel}</legend>
        {t.redesign.searchScopes.map((scope) => <span key={scope} className="search-scope">{scope}</span>)}
      </fieldset>
    </form>
  );
}
