import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { usePlayer } from "@/player/PlayerProvider";
import type { Meeting, Task, Transcript } from "@/api/types";
import { useSummary, useTasks } from "@/api/tasks";
import { EvidenceChip } from "@/player/EvidenceChip";
import { Avatar, Banner, Card, DuePill, Empty, ErrorBox, Pill, Spinner } from "@/ui";
import { t } from "@/i18n";
import { WorkPill } from "@/features/tasks/TaskManagerPage";

export const reviewTone = { draft: "warning", approved: "success", rejected: "neutral" } as const;

export function useSpeakerName(transcript?: Transcript) {
  return useMemo(() => {
    const map = Object.fromEntries((transcript?.speakers ?? []).map((s, i) => [s.speaker_id, s.display_name ?? t.speakers.voice(i + 1)]));
    return (sid?: string | null) => (sid ? map[sid] ?? null : null);
  }, [transcript]);
}

/** Summary tab (v2 "Key points"): meetings.summary (P04), one numbered point per sentence. */
export function SummaryTab({ m }: { m: Meeting }) {
  const summary = useSummary(m.meeting_id);
  if (summary.isLoading) return <Spinner label={t.common.loading} />;
  if (summary.isError) return <ErrorBox error={summary.error} onRetry={() => summary.refetch()} />;
  const points = (summary.data ?? "").split(/(?<=\.)\s+/).map((p) => p.trim()).filter(Boolean);
  return (
    <Card className="points">
      <div className="points-head">
        <h2>{t.meeting.keyPoints}</h2>
        {m.review_state === "confirmed" ? <Pill tone="success">{t.meeting.confirmedByHost}</Pill> : <Pill tone="warning">{t.meeting.aiDraft}</Pill>}
        {m.is_demo && <span className="demo-label">{t.common.demoLabel}</span>}
      </div>
      {points.length ? points.map((p, i) => (
        <div key={i} className="point"><span className="num-badge">{i + 1}</span><div className="point-body"><p>{p}</p></div></div>
      )) : <Empty title={t.meeting.noSummary} />}
    </Card>
  );
}

function TaskStatus({ m, task }: { m: Meeting; task: Task }) {
  if (m.review_state === "confirmed") return <WorkPill status={task.work_status} />;
  return <Pill tone={reviewTone[task.status]}>{t.tasks[task.status]}</Pill>;
}

/** Tasks tab (v2 table): task with its evidence, assignee, deadline, status. Participants see it read-only. */
export function TasksTab({ m, transcript }: { m: Meeting; transcript?: Transcript }) {
  const tasks = useTasks(m.meeting_id);
  const speakerName = useSpeakerName(transcript);
  const { playSegment } = usePlayer();
  const [, setParams] = useSearchParams();
  if (tasks.isLoading) return <Spinner label={t.common.loading} />;
  if (tasks.isError) return <ErrorBox error={tasks.error} onRetry={() => tasks.refetch()} />;
  const list = (tasks.data?.tasks ?? []).filter((x) => x.status !== "rejected");
  if (!list.length) return <Empty title={t.tasks.none} />;
  return (
    <>
      <Banner kind="info">{m.review_state === "confirmed" ? t.meeting.tasksLive : t.meeting.inReviewBanner}</Banner>
      <section className="card tbl-card">
        <table className="tbl meeting-tasks">
          <thead><tr><th>{t.cols.task}</th><th>{t.cols.assignee}</th><th>{t.cols.deadline}</th><th>{t.cols.status}</th></tr></thead>
          <tbody>
            {list.map((x) => (
              <tr key={x.task_id}>
                <td className="t">
                  {x.title}
                  {x.source === "manual" && <> <Pill tone="info">{t.tasks.manual}</Pill></>}
                  <small className="ev-line">
                    {x.evidence.map((e) => (
                      <EvidenceChip key={e.segment_id + e.quote} compact meetingId={m.meeting_id} ev={e} speaker={speakerName(e.speaker_id)} />
                    ))}
                    <button type="button" className="link-btn ev-go" onClick={() => {
                      // play the clip (inside the click: autoplay rules) and show its line with the quote marked
                      const e = x.evidence[0];
                      playSegment({ meetingId: m.meeting_id, segmentId: e.segment_id, startMs: e.start_ms ?? 0, endMs: e.end_ms, speaker: speakerName(e.speaker_id), quote: e.quote });
                      setParams({ tab: "transcript" }, { replace: true });
                    }}>{t.meeting.goTranscript} →</button>
                  </small>
                </td>
                <td>
                  <span className="who-cell">
                    <Avatar name={x.assignee.display_name} id={x.assignee.display_name} size={24} />
                    {x.assignee.display_name ?? <span className="hint">{t.common.unassigned}</span>}
                  </span>
                </td>
                <td title={x.deadline_text ?? undefined}><DuePill deadline={x.deadline} done={x.work_status === "done"} /></td>
                <td><TaskStatus m={m} task={x} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
