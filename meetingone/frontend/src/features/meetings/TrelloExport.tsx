import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { keys } from "@/api/meetings";
import { useRetryExport } from "@/api/tasks";
import type { Meeting } from "@/api/types";
import { errorText } from "@/api/errorText";
import { ApiError } from "@/api/client";
import { Button, Icon, useToast } from "@/ui";
import { t } from "@/i18n";

const POLL_MS = 3000;

/** D20 Trello export of a confirmed meeting (Figma "Meeting Detail": the green "moved to Trello" bar). One line per
 *  state: sending (polls until it settles), done, partly done / failed (host: the reason + Retry), skipped (why),
 *  fake (labelled, nothing was sent, D07). Nothing before the meeting is confirmed or when the export is off. */
export function ExportBanner({ m }: { m: Meeting }) {
  const qc = useQueryClient();
  const toast = useToast();
  const retry = useRetryExport(m.meeting_id);
  const state = m.export_state ?? null;
  const host = m.my_role === "host";
  useEffect(() => {
    if (state !== "pending") return;
    const id = setInterval(() => qc.invalidateQueries({ queryKey: keys.meeting(m.meeting_id), exact: true }), POLL_MS);
    return () => {
      clearInterval(id);
      qc.invalidateQueries({ queryKey: keys.tasks(m.meeting_id) }); // the cards' links arrive with the tasks
      qc.invalidateQueries({ queryKey: ["my-tasks"] });
    };
  }, [state, m.meeting_id, qc]);
  if (m.review_state !== "confirmed" || !state) return null;
  const again = host && ["partial", "failed", "skipped", "fake"].includes(state) && (
    <Button variant="outline" size="sm" busy={retry.isPending}
            onClick={() => retry.mutate(undefined, { onSuccess: () => toast(t.trello.retried), onError: (e) => toast(e instanceof ApiError && e.status === 409 ? t.trello.cantRetry : errorText(e)) })}>
      <Icon name="undo" size={14} /> {t.trello.retry}
    </Button>
  );
  const kind = state === "done" ? "ok" : state === "pending" || state === "fake" ? "info" : "warn";
  const icon = state === "done" ? "check" : state === "pending" ? "upload-arrow" : state === "fake" ? "info" : "warn";
  return (
    <div className={`banner ${kind} trello-bar`} role="status">
      <Icon name={icon} size={16} />
      <span className="tb-text">
        <b>{t.trello.state[state]}</b>
        {state !== "done" && state !== "pending" && host && m.export_error && <small>{m.export_error}</small>}
        {state === "done" && <small>{t.trello.doneSub}</small>}
        {state === "fake" && host && <small>{t.trello.fakeSub}</small>}
      </span>
      {again}
      {(state === "done" || state === "partial") && (
        <a className="btn btn-outline btn-sm" href="https://trello.com" target="_blank" rel="noopener noreferrer">
          {t.trello.openBoard} <Icon name="external" size={14} />
        </a>
      )}
    </div>
  );
}

/** Prompt shown when the current user has not linked a Trello account yet (Figma: My Tasks / Project Detail). */
export function TrelloLinkBanner({ text }: { text: string }) {
  return (
    <div className="banner info trello-bar" role="status">
      <Icon name="info" size={16} />
      <span className="tb-text"><span>{text}</span></span>
      <Link className="btn btn-outline btn-sm" to="/profile">{t.trello.goProfile}</Link>
    </div>
  );
}

/** "Open in Trello" for one task's card (null for tasks not exported yet, or exported by the fake client). */
export function TrelloLink({ url, title }: { url: string | null | undefined; title?: string }) {
  if (!url) return null;
  return (
    <a className="trello-link" href={url} target="_blank" rel="noopener noreferrer" aria-label={title ? `${t.trello.open}: ${title}` : undefined}>
      {t.trello.open} <Icon name="external" size={13} />
    </a>
  );
}
