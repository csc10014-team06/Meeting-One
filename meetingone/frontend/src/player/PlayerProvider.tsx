import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, type ReactNode } from "react";
import { audioUrl } from "@/api/meetings";
import { msToSeconds, secondsToMs } from "@/lib/time";
import { initialPlayer, playerReducer, shouldStop, startPosition, type ActiveClip, type PlayerState } from "./playerState";

type PlayerApi = {
  state: PlayerState;
  /** Plays one segment / evidence. MUST be called from a click handler (autoplay rules). */
  playSegment: (clip: ActiveClip) => void;
  toggle: () => void;
  seekMs: (ms: number) => void;
};

const Ctx = createContext<PlayerApi | null>(null);

/** One <audio> element for the whole app (speakers, meeting, review and My tasks screens share it). */
export function PlayerProvider({ children }: { children: ReactNode }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [state, dispatch] = useReducer(playerReducer, initialPlayer);
  const stateRef = useRef(state);
  stateRef.current = state;
  const pendingSeek = useRef<number | null>(null);

  const playSegment = useCallback((clip: ActiveClip) => {
    const el = audio.current;
    if (!el) return;
    const start = startPosition(clip.startMs);
    const src = audioUrl(clip.meetingId);
    dispatch({ type: "clip", clip });
    if (!el.src.endsWith(src)) {
      // different meeting: swap src, seek once the metadata is known
      pendingSeek.current = start;
      el.src = src;
    } else {
      el.currentTime = msToSeconds(start);
    }
    el.play().catch(() => dispatch({ type: "playing", playing: false }));
  }, []);

  const toggle = useCallback(() => {
    const el = audio.current;
    if (!el || !el.src) return;
    if (el.paused) {
      dispatch({ type: "free" });
      el.play().catch(() => undefined);
    } else el.pause();
  }, []);

  const seekMs = useCallback((ms: number) => {
    const el = audio.current;
    if (!el || !el.src) return;
    el.currentTime = msToSeconds(ms);
    dispatch({ type: "time", ms });
  }, []);

  useEffect(() => {
    const el = audio.current!;
    const onMeta = () => {
      dispatch({ type: "duration", ms: secondsToMs(el.duration || 0) });
      if (pendingSeek.current !== null) {
        el.currentTime = msToSeconds(pendingSeek.current);
        pendingSeek.current = null;
      }
    };
    const onTime = () => {
      const ms = secondsToMs(el.currentTime);
      dispatch({ type: "time", ms });
      if (shouldStop(stateRef.current, ms)) el.pause();
    };
    const onPlay = () => dispatch({ type: "playing", playing: true });
    const onPause = () => dispatch({ type: "playing", playing: false });
    el.addEventListener("loadedmetadata", onMeta);
    el.addEventListener("timeupdate", onTime);
    el.addEventListener("play", onPlay);
    el.addEventListener("pause", onPause);
    el.addEventListener("ended", onPause);
    return () => {
      el.removeEventListener("loadedmetadata", onMeta);
      el.removeEventListener("timeupdate", onTime);
      el.removeEventListener("play", onPlay);
      el.removeEventListener("pause", onPause);
      el.removeEventListener("ended", onPause);
    };
  }, []);

  // Space toggles play when focus is not in a text field
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tg = e.target as HTMLElement;
      if (e.code !== "Space" || !stateRef.current.meetingId) return;
      if (tg.closest("input, textarea, select, button, [contenteditable=true], [role=dialog], [role=listbox]")) return;
      e.preventDefault();
      toggle();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  const value = useMemo(() => ({ state, playSegment, toggle, seekMs }), [state, playSegment, toggle, seekMs]);
  return (
    <Ctx.Provider value={value}>
      {children}
      <audio ref={audio} preload="metadata" data-testid="player-audio" hidden />
    </Ctx.Provider>
  );
}

export function usePlayer(): PlayerApi {
  const p = useContext(Ctx);
  if (!p) throw new Error("usePlayer outside PlayerProvider");
  return p;
}
