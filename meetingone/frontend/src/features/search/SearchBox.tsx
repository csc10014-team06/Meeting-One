// OWNER: the Search member. Sidebar search box (slot added by the contract PR in AppShell).
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { t } from "@/strings.vi";

export function SearchBox() {
  const [q, setQ] = useState("");
  const nav = useNavigate();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (q.trim().length >= 2) nav(`/search?q=${encodeURIComponent(q.trim())}`);
  };
  return (
    <form role="search" onSubmit={submit} className="px-2">
      <input className="search" type="search" placeholder={t.search.placeholder} aria-label={t.search.placeholder}
             value={q} onChange={(e) => setQ(e.target.value)} />
    </form>
  );
}
