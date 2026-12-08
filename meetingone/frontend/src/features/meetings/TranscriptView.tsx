import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "@/api/client";
import { useUpdateSegment } from "@/api/meetings";
import type { Segment, Transcript } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { usePlayer } from "@/player/PlayerProvider";
import { activeSegmentId, splitQuote } from "@/player/playerState";
import { Avatar, Button, Card, Empty, Icon } from "@/ui";
import { t } from "@/i18n";

type Highlight = { segmentId: string; quote: string } | null;

/** The evidence being played: its quote is highlighted inside its transcript line (exact substring, rule 5). */
export function evidenceHighlight(clip: { meetingId: string; segmentId?: string; quote?: string | null } | null, meetingId: string,
                                  segments: Segment[]): Highlight {
  if (!clip || clip.meetingId !== meetingId || !clip.segmentId || !clip.quote) return null;
  const seg = segments.find((g) => g.segment_id === clip.segmentId);
  if (!seg || seg.text === clip.quote || !seg.text.includes(clip.quote)) return null;
  return { segmentId: seg.segment_id, quote: clip.quote };
}

function EditLine({ meetingId, seg, onDone }: { meetingId: string; seg: Segment; onDone: () => void }) {
  const update = useUpdateSegment(meetingId);
  const [text, setText] = useState(seg.text);
  const err = update.error instanceof ApiError
    ? update.error.status === 409
      ? (Array.isArray(update.error.details.task_ids) && update.error.details.task_ids.length
        ? `${t.meeting.editBlocked} (${(update.error.details.task_ids as string[]).join(", ")})` : t.review.readOnly)
      : update.error.message
    : update.error ? t.common.networkError : null;
  return (
    <div className="flex flex-col gap-2" style={{ padding: "10px 12px" }}>
      <textarea className="input" value={text} maxLength={5000} autoFocus aria-label={t.meeting.editLine} onChange={(e) => setText(e.target.value)} />
      {err && <p className="err-text" role="alert">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" busy={update.isPending} disabled={!text.trim() || text === seg.text}
                onClick={() => update.mutate({ segmentId: seg.segment_id, text }, { onSuccess: onDone })}>{t.common.save}</Button>
        <Button size="sm" variant="outline" onClick={onDone}>{t.common.cancel}</Button>
      </div>
    </div>
  );
}

/** Transcript tab: click a line to play it; the line under the playhead is highlighted and scrolled into view; the quote
 *  of the evidence being played is marked. The host can correct the text before confirm (segment_id never changes). */
export function TranscriptView({ meetingId, transcript, highlight, editable, readOnly, focusSegmentId }: {
  meetingId: string; transcript: Transcript; highlight?: Highlight; editable?: boolean; readOnly?: boolean;
  /** From `?seg=` (Search hit, Ask citation): this line is marked and scrolled into view. */
  focusSegmentId?: string | null;
}) {
  const { playSegment, state } = usePlayer();
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const names = useMemo(() => Object.fromEntries(transcript.speakers.map((s, i) => [s.speaker_id, s.display_name ?? t.speakers.voice(i + 1)])), [transcript]);
  const segs = useMemo(() => transcript.segments.filter((g) => !q || g.text.toLowerCase().includes(q.toLowerCase())), [transcript, q]);
  const playingHere = state.meetingId === meetingId;
  const current = playingHere ? activeSegmentId(transcript.segments, state.currentMs) : null;
  const hl = highlight ?? evidenceHighlight(state.clip, meetingId, transcript.segments);
  const refs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    if (current && state.playing) refs.current[current]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [current, state.playing]);

  useEffect(() => {
    if (hl) refs.current[hl.segmentId]?.scrollIntoView({ block: "center" });
  }, [hl?.segmentId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (focusSegmentId && !hl) refs.current[focusSegmentId]?.scrollIntoView?.({ block: "center" });
  }, [focusSegmentId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!transcript.segments.length) return <Empty title={t.meeting.noTranscript} />;
  return (
    <Card className="transcript">
      <div className="transcript-top">
        <input className="search" placeholder={t.meeting.transcriptSearch} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t.meeting.transcriptSearch} />
        {editable && <span className="hint">{t.meeting.editHint}</span>}
        {readOnly && <span className="pill p-neutral ro-pill">{t.meeting.readOnly}</span>}
      </div>
      {segs.map((g) => {
        const parts = hl?.segmentId === g.segment_id ? splitQuote(g.text, hl.quote) : null;
        return (
          <div key={g.segment_id} ref={(el) => { refs.current[g.segment_id] = el; }} className="flex items-start gap-1" data-segment={g.segment_id}>
            {editing === g.segment_id ? (
              <div className="flex-1"><EditLine meetingId={meetingId} seg={g} onDone={() => setEditing(null)} /></div>
            ) : (
              <button
                type="button"
                className={`t-line ${current === g.segment_id ? "playing" : ""} ${hl?.segmentId === g.segment_id || focusSegmentId === g.segment_id ? "hl" : ""}`}
                onClick={() => playSegment({ meetingId, segmentId: g.segment_id, startMs: g.start_ms, endMs: g.end_ms, speaker: names[g.speaker_id], quote: g.text })}
              >
                {/* v3 (Figma 07): one row per line: time | speaker | words */}
                <span className="mono t-time">{fmtClock(g.start_ms)}</span>
                <span className="t-who">
                  <Avatar name={names[g.speaker_id]} id={transcript.speakers.find((x) => x.speaker_id === g.speaker_id)?.display_name ?? g.speaker_id} />
                  <span className="who">{names[g.speaker_id]}</span>
                </span>
                <p>{parts ? <>{parts[0]}<mark className="q-hl">{parts[1]}</mark>{parts[2]}</> : g.text}</p>
              </button>
            )}
            {editable && editing !== g.segment_id && (
              <button type="button" className="icon-btn" style={{ marginTop: 10 }} title={t.meeting.editLine}
                      aria-label={`${t.meeting.editLine} ${fmtClock(g.start_ms)}`} onClick={() => setEditing(g.segment_id)}>
                <Icon name="edit" size={14} />
              </button>
            )}
          </div>
        );
      })}
    </Card>
  );
}
