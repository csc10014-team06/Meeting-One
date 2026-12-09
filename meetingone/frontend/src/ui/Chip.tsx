import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Chip({ pressed, className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { pressed?: boolean }) {
  return <button type="button" className={`chip ${className}`} aria-pressed={pressed} {...rest} />;
}

export type Tone = "neutral" | "info" | "warning" | "danger" | "success" | "dashed" | "todo";

export function Pill({ tone = "neutral", children, className = "" }: { tone?: Tone; children: ReactNode; className?: string }) {
  return <span className={`pill p-${tone} ${className}`}>{children}</span>;
}

/** v3 StatusBadge: one quiet pill (subtle bg + border) told apart only by its 7px dot colour. */
export function Badge({ tone = "neutral", children, className = "" }: { tone?: Tone; children: ReactNode; className?: string }) {
  return <span className={`sbadge ${className}`}><i className={`sdot d-${tone}`} aria-hidden="true" />{children}</span>;
}
