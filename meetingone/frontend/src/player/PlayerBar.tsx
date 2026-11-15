import { fmtClock } from "@/lib/time";
import { PauseIcon, PlayIcon, Wave } from "@/ui";
import { t } from "@/strings.vi";
import { usePlayer } from "./PlayerProvider";

/** Bottom player bar (prototype .player): play/pause, scrubber, mm:ss / mm:ss, "now playing: speaker + quote". */
export function PlayerBar() {
  const { state, toggle, seekMs } = usePlayer();
  if (!state.meetingId) return null;
  const frac = state.durationMs ? state.currentMs / state.durationMs : 0;
  return (
    <div className="player-wrap">
      <div className="player" role="region" aria-label="Trình phát">
        <button type="button" className="big-play" onClick={toggle} aria-label={state.playing ? t.player.pause : t.player.play}>
          {state.playing ? <PauseIcon size={14} /> : <PlayIcon size={14} />}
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
      </div>
    </div>
  );
}
