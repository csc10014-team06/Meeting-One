import type { Evidence } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { PlayIcon } from "@/ui";
import { t } from "@/i18n";
import { usePlayer } from "./PlayerProvider";

/** The timestamp button on a task: plays the moment the task was said. A real <button> (keyboard). */
export function EvidenceChip({ meetingId, ev, speaker, compact }: { meetingId: string; ev: Evidence; speaker?: string | null; compact?: boolean }) {
  const { playSegment, state } = usePlayer();
  const start = ev.start_ms ?? 0;
  const active = state.clip?.meetingId === meetingId && state.clip.segmentId === ev.segment_id && state.playing;
  const play = () => playSegment({ meetingId, segmentId: ev.segment_id, startMs: start, endMs: ev.end_ms, speaker, quote: ev.quote });
  if (compact) {
    return (
      <button type="button" className={`ev-chip ${active ? "active" : ""}`} onClick={play} title={`${t.tasks.playEvidence}: “${ev.quote}”`} aria-pressed={active}>
        <PlayIcon size={8} color="currentColor" /> <strong>{fmtClock(start)}</strong>
        {ev.quote && <span className="q">“{ev.quote}”</span>}
      </button>
    );
  }
  return (
    <button type="button" className="evidence" onClick={play} title={t.tasks.playEvidence} aria-pressed={active}>
      <span className="t"><PlayIcon /> {fmtClock(start)}</span>
      <q>{ev.quote}</q>
    </button>
  );
}
