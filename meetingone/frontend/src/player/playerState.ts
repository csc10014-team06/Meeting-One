// Pure player logic (unit-tested). Times are ms; seconds only appear in PlayerProvider via msToSeconds.

export const LEAD_IN_MS = 300; // start a little before start_ms: the pipeline cuts clips with 150 ms padding
export const TAIL_MS = 300;    // and stop a little after end_ms

export type ActiveClip = {
  meetingId: string;
  segmentId?: string;
  startMs: number;
  endMs?: number;      // set when the play came from evidence / a line: auto-pause there
  speaker?: string | null;
  quote?: string | null;
};

export type PlayerState = {
  meetingId: string | null;
  playing: boolean;
  currentMs: number;
  durationMs: number;
  clip: ActiveClip | null;
};

export const initialPlayer: PlayerState = { meetingId: null, playing: false, currentMs: 0, durationMs: 0, clip: null };

export type PlayerAction =
  | { type: "clip"; clip: ActiveClip }
  | { type: "playing"; playing: boolean }
  | { type: "time"; ms: number }
  | { type: "duration"; ms: number }
  | { type: "free" } // user pressed play by hand: no auto-stop at the clip end any more
  | { type: "reset" };

export function playerReducer(s: PlayerState, a: PlayerAction): PlayerState {
  switch (a.type) {
    case "clip":
      return {
        ...s,
        meetingId: a.clip.meetingId,
        clip: a.clip,
        currentMs: startPosition(a.clip.startMs),
        durationMs: a.clip.meetingId === s.meetingId ? s.durationMs : 0,
      };
    case "playing":
      return { ...s, playing: a.playing };
    case "time":
      return { ...s, currentMs: a.ms };
    case "duration":
      return { ...s, durationMs: a.ms };
    case "free":
      return s.clip ? { ...s, clip: { ...s.clip, endMs: undefined } } : s;
    case "reset":
      return initialPlayer;
  }
}

export function startPosition(startMs: number): number {
  return Math.max(0, startMs - LEAD_IN_MS);
}

/** Pause once the evidence clip has been heard (end_ms + tail). Free play (no endMs) never stops. */
export function shouldStop(s: PlayerState, ms: number): boolean {
  return !!(s.playing && s.clip?.endMs !== undefined && ms >= s.clip.endMs + TAIL_MS);
}

/** The transcript line under the playhead (segments sorted by start). */
export function activeSegmentId<T extends { segment_id: string; start_ms: number; end_ms: number }>(segs: T[], ms: number): string | null {
  for (const g of segs) if (ms >= g.start_ms && ms < g.end_ms) return g.segment_id;
  return null;
}

/** Split text around the quote (exact substring guaranteed by the pipeline) for highlighting. */
export function splitQuote(text: string, quote: string | null | undefined): [string, string, string] | null {
  if (!quote) return null;
  const i = text.indexOf(quote);
  if (i < 0) return null;
  return [text.slice(0, i), quote, text.slice(i + quote.length)];
}
