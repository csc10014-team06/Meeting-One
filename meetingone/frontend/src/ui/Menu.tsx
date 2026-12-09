import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Icon } from "./Icon";

export type MenuItem = { label: ReactNode; onSelect: () => void; danger?: boolean; disabled?: boolean };

/** v3 "⋯" overflow button (32x32) with a small menu of secondary actions. Keyboard: Enter/Space opens, arrows move,
 *  Esc closes and returns focus to the button. Falsy items are skipped, so callers can write `cond && {...}`. */
export function Menu({ label, items, compact, align = "right" }: {
  label: string; items: (MenuItem | false | null | undefined)[]; compact?: boolean; align?: "left" | "right" | "up";
}) {
  const list = items.filter(Boolean) as MenuItem[];
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const first = box.current?.querySelector<HTMLButtonElement>("[role=menuitem]:not([disabled])");
    first?.focus();
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  if (!list.length) return null;
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") { e.stopPropagation(); setOpen(false); btn.current?.focus(); return; }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const els = [...(box.current?.querySelectorAll<HTMLButtonElement>("[role=menuitem]:not([disabled])") ?? [])];
    const i = els.indexOf(document.activeElement as HTMLButtonElement);
    els[(i + (e.key === "ArrowDown" ? 1 : els.length - 1)) % els.length]?.focus();
  };
  return (
    <div ref={box} className="menu-wrap" onKeyDown={onKey}>
      <button ref={btn} type="button" className={compact ? "more-btn compact" : "more-btn"} aria-label={label} title={label}
              aria-haspopup="menu" aria-expanded={open} aria-controls={open ? id : undefined}
              onClick={(e) => { e.stopPropagation(); e.preventDefault(); setOpen((o) => !o); }}>
        <Icon name="more" size={16} />
      </button>
      {open && (
        <div id={id} role="menu" aria-label={label} className={`menu menu-${align}`}>
          {list.map((x, i) => (
            <button key={i} type="button" role="menuitem" disabled={x.disabled} className={x.danger ? "danger" : ""}
                    onClick={(e) => { e.stopPropagation(); e.preventDefault(); setOpen(false); x.onSelect(); }}>
              {x.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
