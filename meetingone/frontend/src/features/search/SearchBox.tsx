// OWNER: the Search member. The top-bar search pill (Figma v3 "Tìm hoặc hỏi AI"); Enter or "Search" opens /search?q=.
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
    <form role="search" onSubmit={submit} className="top-search">
      <input
        type="search"
        maxLength={200}
        placeholder={t.fig.searchPlaceholder}
        aria-label={t.fig.searchPlaceholder}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={onKeyDown}
      />
      <button type="submit" className="go">{t.fig.searchGo}</button>
    </form>
  );
}
