import { t } from "@/i18n";
import { ApiError } from "@/api/client";
import { errorText } from "@/api/errorText";
import type { ReactNode } from "react";

export function Empty({ title, children }: { title: ReactNode; children?: ReactNode }) {
  return <div className="empty"><b>{title}</b>{children}</div>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 p-6 text-ink-600" role="status">
      <span className="spinner" aria-hidden="true" /> {label}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  // server errors in the user's language (by code); other errors keep their own text
  const msg = error instanceof ApiError ? errorText(error) : error instanceof Error ? error.message : String(error);
  return (
    <div className="fail-card" role="alert">
      <div>{msg}</div>
      {onRetry && <button type="button" className="btn btn-outline btn-sm" onClick={onRetry}>{t.common.retry}</button>}
    </div>
  );
}
