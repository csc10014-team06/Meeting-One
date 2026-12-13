// Every person on a task (D17: one task, several assignees). No work status in the app since D20 (work is tracked in
// Notion): a person only carries a "Flagged" pill while their own flag on the task is open.
import type { Flag, TaskAssignee } from "@/api/types";
import { useSelfName } from "@/app/AuthProvider";
import { Avatar, Badge } from "@/ui";
import { t } from "@/i18n";

/** True while this person's own flag on the task is open. */
export function personFlagged(a: Pick<TaskAssignee, "user_id">, flags?: Flag[] | null): boolean {
  return !!a.user_id && !!flags?.some((f) => f.by?.user_id === a.user_id && !f.resolved_at);
}

export function FlagPill() {
  return <Badge tone="danger">{t.tm.flagged}</Badge>;
}

/** Avatar + name per assignee, with a "Flagged" pill for each person whose own flag is open. */
export function AssigneeList({ rows, flags }: { rows: TaskAssignee[]; flags?: Flag[] | null }) {
  const self = useSelfName();
  if (!rows.length) return <span className="hint">{t.common.unassigned}</span>;
  return (
    <ul className="as-list">
      {rows.map((a, i) => {
        const unresolved = !a.user_id && !a.guest_id;
        return (
          <li key={a.user_id ? `u${a.user_id}` : a.guest_id ? `g${a.guest_id}` : `?${i}`} className="who-cell" data-testid="assignee">
            <Avatar name={a.display_name} id={a.user_id ?? a.display_name} src={a.avatar_url} size={22} />
            <span className={unresolved ? "as-unresolved" : undefined}>
              {self(a.user_id, a.display_name) ?? t.review.unresolved}{unresolved ? " (?)" : ""}
              {a.guest_id ? <small className="hint"> · {t.guests.tag}</small> : null}
            </span>
            {personFlagged(a, flags) && <FlagPill />}
          </li>
        );
      })}
    </ul>
  );
}
