import { useMemo } from "react";

function rand(seed: number) {
  let s = seed;
  return () => (s = (s * 9301 + 49297) % 233280) / 233280;
}

/** Waveform bars (as in the prototype). `levels` (0..1 per bar) drives the live recording bars. */
export function Wave({ bars = 40, played = 0, seed = 3, levels, onSeek, height }: {
  bars?: number; played?: number; seed?: number; levels?: number[]; onSeek?: (frac: number) => void; height?: number;
}) {
  const heights = useMemo(() => {
    const r = rand(bars * 7 + seed);
    return Array.from({ length: bars }, () => 25 + r() * 75);
  }, [bars, seed]);
  return (
    <div
      className="wave"
      style={height ? { height } : undefined}
      onClick={onSeek ? (e) => {
        const box = e.currentTarget.getBoundingClientRect();
        onSeek(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)));
      } : undefined}
      aria-hidden="true"
    >
      {heights.map((h, i) => (
        <i key={i} className={i / bars < played ? "played" : ""}
           style={{ height: `${levels ? Math.max(8, Math.min(100, (levels[i] ?? 0) * 100)) : h}%` }} />
      ))}
    </div>
  );
}
