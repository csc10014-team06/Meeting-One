import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { usePlayer } from "@/player/PlayerProvider";
import type { Meeting, Transcript } from "@/api/types";
import { useSummary, useTasks } from "@/api/tasks";
import { Card, Empty, ErrorBox, Spinner } from "@/ui";
import { t } from "@/strings.vi";
import { TaskCard } from "./TaskCard";

export function useSpeakerName(transcript?: Transcript) {
  return useMemo(() => {
    const map = Object.fromEntries((transcript?.speakers ?? []).map((s, i) => [s.speaker_id, s.display_name ?? `Người nói ${i + 1}`]));
    return (sid?: string | null) => (sid ? map[sid] ?? null : null);
  }, [transcript]);
}

/** Summary tab (biên bản): meetings.summary (P04) + who does what. */
export function SummaryTab({ m }: { m: Meeting }) {
  const summary = useSummary(m.meeting_id);
  const tasks = useTasks(m.meeting_id);
  if (summary.isLoading) return <Spinner label={t.common.loading} />;
  if (summary.isError) return <ErrorBox error={summary.error} onRetry={() => summary.refetch()} />;
  const kept = (tasks.data?.tasks ?? []).filter((x) => x.status !== "rejected");
  return (
    <div className="final-grid">
      <Card className="points">
        <div className="points-head"><h2>{t.meeting.tabs.summary}</h2>{m.is_demo && <span className="demo-label">{t.common.demoLabel}</span>}</div>
        {summary.data ? summary.data.split(/(?<=\.)\s+/).filter(Boolean).map((p, i) => (
          <div key={i} className="point"><span className="num-badge">{i + 1}</span><div className="point-body"><p>{p}</p></div></div>
        )) : <Empty title={t.meeting.noSummary} />}
      </Card>
      <Card className="panel">
        <h2>{t.meeting.tabs.tasks} <span className="hint">{kept.length}</span></h2>
        <table className="final-table">
          <tbody>
            {kept.map((x) => (
              <tr key={x.task_id}>
                <td>{x.title}</td>
                <td><span className="who">{x.assignee.display_name ?? t.common.unassigned}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

/** Tasks tab: every task with its evidence (participants see them read-only). */
export function TasksTab({ m, transcript }: { m: Meeting; transcript?: Transcript }) {
  const tasks = useTasks(m.meeting_id);
  const speakerName = useSpeakerName(transcript);
  const { playSegment } = usePlayer();
  const [, setParams] = useSearchParams();
  if (tasks.isLoading) return <Spinner label={t.common.loading} />;
  if (tasks.isError) return <ErrorBox error={tasks.error} onRetry={() => tasks.refetch()} />;
  const list = tasks.data?.tasks ?? [];
  if (!list.length) return <Empty title={t.tasks.none} />;
  return (
    <div className="task-grid">
      {list.map((x) => (
        <TaskCard key={x.task_id} meetingId={m.meeting_id} task={x} speakerName={speakerName}
                  onShowInTranscript={(e) => {
                    // play the clip (inside the click, autoplay rules) and show its line with the quote marked
                    playSegment({ meetingId: m.meeting_id, segmentId: e.segment_id, startMs: e.start_ms ?? 0, endMs: e.end_ms, speaker: speakerName(e.speaker_id), quote: e.quote });
                    setParams({ tab: "transcript" }, { replace: true });
                  }} />
      ))}
    </div>
  );
}
