import type { ReactNode } from "react";
import type { Evidence, Task } from "@/api/types";
import { fmtDeadline } from "@/lib/time";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Avatar, Card, Pill } from "@/ui";
import { t } from "@/strings.vi";

export const reviewTone = { draft: "warning", approved: "success", rejected: "neutral" } as const;

/** One task (prototype .tcard): title, assignee, deadline, evidence chips that play the moment it was said. */
export function TaskCard({ meetingId, task, speakerName, actions, onShowInTranscript }: {
  meetingId: string; task: Task; speakerName: (sid?: string | null) => string | null; actions?: ReactNode;
  onShowInTranscript?: (ev: Evidence) => void;
}) {
  const who = task.assignee.display_name;
  return (
    <Card className={`tcard ${who ? "" : "warn"}`}>
      <div className="flex flex-wrap gap-2">
        <Pill tone={reviewTone[task.status]}>{t.tasks[task.status]}</Pill>
        {task.source === "manual" && <Pill tone="info">{t.tasks.manual}</Pill>}
        {task.work_status && <Pill tone={task.work_status === "done" ? "success" : "neutral"}>{t.tasks.work[task.work_status]}</Pill>}
        {task.confidence != null && task.status === "draft" && <span className="hint">{t.tasks.confidence(Math.round(task.confidence * 100))}</span>}
      </div>
      <h3 style={task.status === "rejected" ? { textDecoration: "line-through", color: "var(--ink-600)" } : undefined}>{task.title}</h3>
      <div className="who-row">
        <span><Avatar name={who} id={task.assignee.user_id ?? who} size={24} /> {who ?? t.common.unknownPerson}</span>
        <span className="due" title={task.deadline_text ?? undefined}>{fmtDeadline(task.deadline)}</span>
      </div>
      {task.deadline_text && <span className="hint">“{task.deadline_text}”</span>}
      <div className="flex flex-col gap-2">
        {task.evidence.map((e) => (
          <div key={e.segment_id + e.quote} className="flex flex-col gap-1">
            <EvidenceChip meetingId={meetingId} ev={e} speaker={speakerName(e.speaker_id)} />
            {onShowInTranscript && (
              <button type="button" className="link-btn" style={{ alignSelf: "flex-start", fontSize: 12 }} onClick={() => onShowInTranscript(e)}>
                {t.meeting.goTranscript} →
              </button>
            )}
          </div>
        ))}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </Card>
  );
}
