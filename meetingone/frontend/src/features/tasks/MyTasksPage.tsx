import { useState } from "react";
import { Link } from "react-router-dom";
import { useMyTasks, useUpdateMyTask } from "@/api/tasks";
import type { MyTask, WorkStatus } from "@/api/types";
import { fmtDate } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Chip, DuePill, Empty, ErrorBox, Spinner, useToast } from "@/ui";
import { t } from "@/strings.vi";

const FILTERS: (WorkStatus | "")[] = ["", "todo", "in_progress", "done"];

function Row({ task, index }: { task: MyTask; index: number }) {
  const update = useUpdateMyTask();
  const toast = useToast();
  const done = task.work_status === "done";
  return (
    <div className={`task-row ${done ? "done" : ""}`}>
      <span className="task-num">{index + 1}</span>
      <div className="task-body">
        <span className="task-title" style={done ? { textDecoration: "line-through", color: "var(--ink-600)" } : undefined}>{task.title}</span>
        <div className="flex flex-wrap items-center gap-2 hint">
          <DuePill deadline={task.deadline} done={done} />
          <span>{t.myTasks.from}: <Link className="link-btn" to={`/meetings/${task.meeting.meeting_id}?tab=tasks`}>{task.meeting.title || task.meeting.meeting_id}</Link> · {fmtDate(task.meeting.meeting_date)}</span>
        </div>
        <div className="flex flex-col gap-2">
          {task.evidence.map((e) => <EvidenceChip key={e.segment_id + e.quote} meetingId={task.meeting.meeting_id} ev={e} />)}
        </div>
      </div>
      <select
        className="mini-select"
        aria-label={`Trạng thái: ${task.title}`}
        value={task.work_status ?? "todo"}
        disabled={update.isPending}
        onChange={(e) => update.mutate({ meetingId: task.meeting.meeting_id, taskId: task.task_id, work_status: e.target.value as WorkStatus },
                                       { onSuccess: () => toast(t.myTasks.updated) })}
      >
        {(["todo", "in_progress", "done"] as const).map((s) => <option key={s} value={s}>{t.tasks.work[s]}</option>)}
      </select>
    </div>
  );
}

/** 07 · My tasks (compact list, the chosen layout; no Kanban). */
export function MyTasksPage() {
  const [filter, setFilter] = useState<WorkStatus | "">("");
  const all = useMyTasks();
  const q = useMyTasks(filter);
  const counts = (s: WorkStatus | "") => (all.data ?? []).filter((x) => !s || x.work_status === s).length;
  const total = counts("");
  const doneN = counts("done");
  return (
    <>
      <div className="tasks-intro">
        <div>
          <h1 className="page-title">{t.myTasks.title}</h1>
          <p>{t.myTasks.sub}</p>
        </div>
        <div className="progress-box">
          <div className="txt"><b>{doneN}/{total}</b> {t.tasks.work.done.toLowerCase()}<div className="bar"><i style={{ width: `${total ? (doneN / total) * 100 : 0}%` }} /></div></div>
        </div>
      </div>
      <div className="filter-row">
        {FILTERS.map((f) => (
          <Chip key={f || "all"} pressed={filter === f} onClick={() => setFilter(f)}>
            {f ? t.tasks.work[f] : t.myTasks.all} ({counts(f)})
          </Chip>
        ))}
      </div>
      {q.isLoading ? <Spinner label={t.common.loading} /> : q.isError ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
        : !q.data?.length ? <div className="task-list"><Empty title={t.myTasks.empty}>{t.myTasks.emptySub}</Empty></div>
        : <div className="task-list">{q.data.map((x, i) => <Row key={`${x.meeting.meeting_id}/${x.task_id}`} task={x} index={i} />)}</div>}
    </>
  );
}
