// Every person on a task with their own status pill (D17: one task, several assignees, each with their own work status).
import type { ReactNode } from "react";
import type { Flag, TaskAssignee } from "@/api/types";
import { useSelfName } from "@/app/AuthProvider";
import { Avatar } from "@/ui";
import { t } from "@/i18n";
import { WorkPill } from "./TaskManagerPage";

/** One person's column: "flagged" while their own flag is open, else their own work status (null before confirm). */
export function personStatus(a: Pick<TaskAssignee, "user_id" | "work_status">, flags?: Flag[] | null): string | null {
  if (a.user_id && flags?.some((f) => f.by?.user_id === a.user_id && !f.resolved_at)) return "flagged";
  return a.work_status;
}

/** Avatar + name + status pill per assignee. `status(a)` may return a control (the host's select for a guest row);
 *  undefined falls back to the read-only pill. */
export function AssigneeList({ rows, flags, showStatus = true, status }: {
  rows: TaskAssignee[]; flags?: Flag[] | null; showStatus?: boolean; status?: (a: TaskAssignee, i: number) => ReactNode | undefined;
}) {
  const self = useSelfName();
  if (!rows.length) return <span className="hint">{t.common.unassigned}</span>;
  return (
    <ul className="as-list">
      {rows.map((a, i) => {
        const unresolved = !a.user_id && !a.guest_id;
        const custom = status?.(a, i);
        return (
          <li key={a.user_id ? `u${a.user_id}` : a.guest_id ? `g${a.guest_id}` : `?${i}`} className="who-cell" data-testid="assignee">
            <Avatar name={a.display_name} id={a.user_id ?? a.display_name} src={a.avatar_url} size={22} />
            <span className={unresolved ? "as-unresolved" : undefined}>
              {self(a.user_id, a.display_name) ?? t.review.unresolved}{unresolved ? " (?)" : ""}
              {a.guest_id ? <small className="hint"> · {t.guests.tag}</small> : null}
            </span>
            {custom !== undefined ? custom : showStatus ? <WorkPill status={personStatus(a, flags)} /> : null}
            {/* the note dialog promises "everyone in the project sees it": show each person's own note */}
            {a.progress_note && <small className="as-note">{t.tm.notePrefix} {a.progress_note}</small>}
          </li>
        );
      })}
    </ul>
  );
}
