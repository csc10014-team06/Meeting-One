import { useState } from "react";
import { Link } from "react-router-dom";
import { useMyTasks, useUpdateMyTask } from "@/api/tasks";
import type { MyTask, WorkStatus } from "@/api/types";
import { fmtDate } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Chip, DuePill, Empty, ErrorBox, Pill, Select, Spinner, type Tone, useToast } from "@/ui";
import { t } from "@/i18n";

const FILTERS: (WorkStatus | "")[] = ["", "todo", "in_progress", "done"];
const WORK_TONE: Record<string, Tone> = { todo: "neutral", in_progress: "info", done: "success" };

/** To do / In progress / Done, as a pill (read-only places: home, meeting tasks tab). */
export function WorkPill({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  return <Pill tone={WORK_TONE[status] ?? "neutral"}>{t.tasks.work[status] ?? status}</Pill>;
}

function Row({ task }: { task: MyTask }) {
  const update = useUpdateMyTask();
  const toast = useToast();
  const done = task.work_status === "done";
  return (
    <tr className={`my-task ${done ? "done" : ""}`}>
      <td className="t">
        <span style={done ? { textDecoration: "line-through", color: "var(--ink-600)" } : undefined}>{task.title}</span>
        <small className="ev-line">
          {task.evidence.map((e) => <EvidenceChip key={e.segment_id + e.quote} compact meetingId={task.meeting.meeting_id} ev={e} />)}
        </small>
      </td>
      <td>
        <Link className="link-btn" to={`/meetings/${task.meeting.meeting_id}?tab=tasks`}>{task.meeting.title || task.meeting.meeting_id}</Link>
        <small>{fmtDate(task.meeting.meeting_date)}</small>
      </td>
      <td><DuePill deadline={task.deadline} done={done} /></td>
      <td className="status-cell">
        <Select
          className="mini-select"
          aria-label={t.myTasks.statusOf(task.title)}
          value={task.work_status ?? "todo"}
          disabled={update.isPending}
          onChange={(v) => update.mutate({ meetingId: task.meeting.meeting_id, taskId: task.task_id, work_status: v as WorkStatus },
                                         { onSuccess: () => toast(t.myTasks.updated) })}
          options={(["todo", "in_progress", "done"] as const).map((s) => ({ value: s, label: t.tasks.work[s] }))}
        />
      </td>
    </tr>
  );
}

/** 07 · My tasks: the v2 "List" view (the plan's chosen layout; no Kanban board, no flags). */
export function MyTasksPage() {
  const [filter, setFilter] = useState<WorkStatus | "">("");
  const all = useMyTasks();
  const q = useMyTasks(filter);
  const counts = (s: WorkStatus | "") => (all.data ?? []).filter((x) => !s || x.work_status === s).length;
  const total = counts("");
  const doneN = counts("done");
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.myTasks.title}</h1>
          <p>{t.myTasks.sub}</p>
        </div>
        <div className="progress-box">
          <div className="txt"><b>{doneN}/{total}</b> {t.tasks.work.done.toLowerCase()}<div className="bar"><i style={{ width: `${total ? (doneN / total) * 100 : 0}%` }} /></div></div>
        </div>
      </header>
      <div className="chips" role="group" aria-label={t.myTasks.filter}>
        {FILTERS.map((f) => (
          <Chip key={f || "all"} pressed={filter === f} onClick={() => setFilter(f)}>
            {f ? t.tasks.work[f] : t.myTasks.all} ({counts(f)})
          </Chip>
        ))}
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} /> : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : !q.data?.length ? <section className="card empty"><Empty title={t.myTasks.empty}>{t.myTasks.emptySub}</Empty></section>
        : (
          <section className="card tbl-card">
            <table className="tbl my-tasks">
              <thead><tr><th>{t.cols.task}</th><th>{t.cols.meeting}</th><th>{t.cols.deadline}</th><th>{t.cols.status}</th></tr></thead>
              <tbody>{q.data.map((x) => <Row key={`${x.meeting.meeting_id}/${x.task_id}`} task={x} />)}</tbody>
            </table>
          </section>
        )}
    </>
  );
}
