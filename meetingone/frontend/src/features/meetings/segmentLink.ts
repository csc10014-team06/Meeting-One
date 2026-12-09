// Shared by Search and Ask (contract PR): open one moment of a meeting. Neither feature edits this file or MeetingPage.
import { useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { usePlayer } from "@/player/PlayerProvider";

export type SegmentTarget = {
  meetingId: string;
  segmentId: string;
  startMs: number;
  endMs?: number | null;
  speaker?: string | null;
  /** Exact substring of the segment text: it is marked in the transcript line while it plays. */
  quote?: string | null;
};

/** `/meetings/{id}?tab=transcript&seg={segment_id}`: MeetingPage opens the transcript and marks that line. */
export function segmentHref(meetingId: string, segmentId: string): string {
  return `/meetings/${encodeURIComponent(meetingId)}?tab=transcript&seg=${encodeURIComponent(segmentId)}`;
}

/** Call the returned function INSIDE a click handler: it plays the line (autoplay rules) and opens it. */
export function useOpenSegment() {
  const { playSegment } = usePlayer();
  const nav = useNavigate();
  return useCallback((t: SegmentTarget) => {
    playSegment({ meetingId: t.meetingId, segmentId: t.segmentId, startMs: t.startMs, endMs: t.endMs ?? undefined,
                  speaker: t.speaker, quote: t.quote });
    nav(segmentHref(t.meetingId, t.segmentId));
  }, [playSegment, nav]);
}
