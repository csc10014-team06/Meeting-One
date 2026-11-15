import { daysUntil, fmtDeadline } from "@/lib/time";
import { t } from "@/i18n";
import { Pill } from "./Chip";

export function DuePill({ deadline, done }: { deadline: string | null | undefined; done?: boolean }) {
  if (done) return <Pill tone="success">{t.tasks.work.done}</Pill>;
  if (!deadline) return <Pill>{t.myTasks.noDate}</Pill>;
  const d = daysUntil(deadline);
  if (d < 0) return <Pill tone="danger">{t.myTasks.overdue} · {fmtDeadline(deadline)}</Pill>;
  const label = d === 0 ? t.myTasks.today : d === 1 ? t.myTasks.tomorrow : t.myTasks.dueOn(fmtDeadline(deadline));
  return <Pill tone={d <= 2 ? "warning" : "neutral"}>{label}</Pill>;
}
