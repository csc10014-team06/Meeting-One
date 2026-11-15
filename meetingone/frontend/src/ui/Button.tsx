import type { ButtonHTMLAttributes } from "react";

type Variant = "dark" | "outline" | "soft" | "danger" | "danger-outline";

export function Button({ variant = "dark", size, busy, className = "", children, disabled, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm"; busy?: boolean }) {
  return (
    <button type="button" className={`btn btn-${variant} ${size === "sm" ? "btn-sm" : ""} ${className}`}
            disabled={disabled || busy} {...rest}>
      {busy && <span className="spinner" style={{ width: 14, height: 14 }} aria-hidden="true" />}
      {children}
    </button>
  );
}
