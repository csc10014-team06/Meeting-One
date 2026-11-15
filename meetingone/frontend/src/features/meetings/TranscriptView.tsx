import { useEffect, useMemo, useRef, useState } from "react";
import type { Transcript } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { usePlayer } from "@/player/PlayerProvider";
import { activeSegmentId, splitQuote } from "@/player/playerState";
import { Avatar, Card, Empty } from "@/ui";
import { t } from "@/strings.vi";

/** Transcript tab: click a line to play it; the line under the playhead is highlighted and scrolled into view. */
export function TranscriptView({ meetingId, transcript, highlight }: { meetingId: string; transcript: Transcript; highlight?: { segmentId: string; quote: string } | null }) {
  const { playSegment, state } = usePlayer();
  const [q, setQ] = useState("");
  const names = useMemo(() => Object.fromEntries(transcript.speakers.map((s, i) => [s.speaker_id, s.display_name ?? `Người nói ${i + 1}`])), [transcript]);
  const segs = useMemo(() => transcript.segments.filter((g) => !q || g.text.toLowerCase().includes(q.toLowerCase())), [transcript, q]);
  const playingHere = state.meetingId === meetingId;
  const current = playingHere ? activeSegmentId(transcript.segments, state.currentMs) : null;
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (current && state.playing) refs.current[current]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [current, state.playing]);

  if (!transcript.segments.length) return <Empty title={t.meeting.noTranscript} />;
  return (
    <Card className="transcript">
      <div className="transcript-top">
        <input className="search" placeholder={t.meeting.transcriptSearch} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t.meeting.transcriptSearch} />
      </div>
      {segs.map((g) => {
        const parts = highlight?.segmentId === g.segment_id ? splitQuote(g.text, highlight.quote) : null;
        return (
          <button
            key={g.segment_id}
            ref={(el) => { refs.current[g.segment_id] = el; }}
            type="button"
            className={`t-line ${current === g.segment_id ? "playing" : ""} ${highlight?.segmentId === g.segment_id ? "hl" : ""}`}
            onClick={() => playSegment({ meetingId, segmentId: g.segment_id, startMs: g.start_ms, endMs: g.end_ms, speaker: names[g.speaker_id], quote: g.text })}
          >
            <Avatar name={names[g.speaker_id]} id={g.speaker_id} />
            <div className="min-w-0">
              <span className="who">{names[g.speaker_id]}</span>
              <span className="mono">{fmtClock(g.start_ms)}</span>
              <p>{parts ? <>{parts[0]}<mark className="q-hl">{parts[1]}</mark>{parts[2]}</> : g.text}</p>
            </div>
          </button>
        );
      })}
    </Card>
  );
}
