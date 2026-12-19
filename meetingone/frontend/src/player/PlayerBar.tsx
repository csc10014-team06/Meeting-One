import { useLocation } from "react-router-dom";
import { fmtClock } from "@/lib/time";
import { PauseIcon, PlayIcon, Wave } from "@/ui";
import { t } from "@/i18n";
import { usePlayer } from "./PlayerProvider";

// v2 shows the player on every screen that has audio evidence, even before anything is played
const PLAYER_ROUTES = [/^\/meetings\/[^/]+\/(speakers|review)$/, /^\/meetings\/[^/]+$/, /^\/tasks$/, /^\/flags$/];

/** Bottom player bar (prototype .player): play/pause, scrubber, mm:ss / mm:ss, "now playing: speaker + quote", ±10 s. */
export function PlayerBar() {
  const { state, toggle, seekMs } = usePlayer();
  const { pathname } = useLocation();
  const route = pathname !== "/meetings/new" && PLAYER_ROUTES.some((r) => r.test(pathname));
  if (!state.meetingId && !route) return null;
  const idle = !state.meetingId;
  const frac = state.durationMs ? state.currentMs / state.durationMs : 0;
  return (
    <div className="player-wrap">
      <div className="player" role="region" aria-label={t.a11y.player}>
        <button type="button" className="big-play" onClick={toggle} disabled={idle} aria-label={state.playing ? t.player.pause : t.player.play}>
          {state.playing ? <PauseIcon size={14} color="currentColor" /> : <PlayIcon size={14} color="currentColor" />}
        </button>
        <div className="player-mid">
          <div className="player-line">
            <span className="now">
              {state.clip?.speaker || state.clip?.quote ? (
                <>
                  {t.player.now}: {state.clip?.speaker && <b>{state.clip.speaker} · </b>}
                  {state.clip?.quote ? <>“{state.clip.quote}”</> : null}
                </>
              ) : t.player.idle}
            </span>
            <span className="time">{fmtClock(state.currentMs)} / {fmtClock(state.durationMs)}</span>
          </div>
          <Wave bars={90} played={frac} seed={7} onSeek={(f) => state.durationMs && seekMs(f * state.durationMs)} />
        </div>
        <button type="button" className="skip" disabled={idle} aria-label={t.player.back10} onClick={() => seekMs(Math.max(0, state.currentMs - 10_000))}>-10s</button>
        <button type="button" className="skip" disabled={idle} aria-label={t.player.fwd10}
                onClick={() => seekMs(Math.min(state.durationMs || Infinity, state.currentMs + 10_000))}>+10s</button>
      </div>
    </div>
  );
}
