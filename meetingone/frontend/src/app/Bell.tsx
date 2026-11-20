import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMarkRead, useNotifications } from "@/api/work";
import { fmtAgo } from "@/lib/time";
import { Icon } from "@/ui";
import { t } from "@/i18n";

/** v2 bell next to the logo: unread count, a panel with the newest notifications, "Mark all read".
 *  Polls every 30 s (no push in the MVP). Clicking a notification marks it read and opens its page. */
export function Bell() {
  const q = useNotifications();
  const read = useMarkRead();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const unread = q.data?.unread ?? 0;
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  const items = q.data?.items ?? [];
  return (
    <div ref={box} className="bell-wrap">
      <button type="button" className="bell" aria-haspopup="true" aria-expanded={open} aria-label={t.bell.label(unread)}
              onClick={() => setOpen((o) => !o)}>
        <Icon name="bell" size={17} />
        {unread > 0 && <span className="dot">{unread > 99 ? "99+" : unread}</span>}
      </button>
      {open && (
        <div className="bell-panel" role="dialog" aria-label={t.bell.title}>
          <div className="bp-head">
            <b>{t.bell.title}</b>
            {unread > 0 && <button type="button" className="link-btn" onClick={() => read.mutate(undefined)}>{t.bell.markAll}</button>}
          </div>
          {items.length ? items.map((n) => (
            <button key={n.notification_id} type="button" className={`ni ${n.read ? "" : "unread"}`}
                    onClick={() => {
                      if (!n.read) read.mutate([n.notification_id]);
                      setOpen(false);
                      if (n.href) nav(n.href);
                    }}>
              <i className="u" />
              <span>
                {(t.bell.text[n.kind] ?? (() => n.kind))(n.params)}
                <small className="hint" style={{ display: "block", fontWeight: 400 }}>{fmtAgo(n.created_at)}</small>
              </span>
            </button>
          )) : <div className="empty"><b>{t.bell.none}</b></div>}
        </div>
      )}
    </div>
  );
}
