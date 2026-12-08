import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { mustAutoStop, recReducer, type RecState } from "./recorderState";

const BARS = 40;

/** Browser recording for the voice sample: getUserMedia + MediaRecorder (browser default type: webm/opus in
 *  Chrome/Firefox, mp4 in Safari; the backend converts either with ffmpeg) + an AnalyserNode for the live bars. */
export function useRecorder() {
  const [state, dispatch] = useReducer(recReducer, { kind: "idle" } as RecState);
  const [levels, setLevels] = useState<number[]>(() => Array(BARS).fill(0));
  const rec = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  const timers = useRef<{ tick?: number; raf?: number; t0: number }>({ t0: 0 });
  const urlRef = useRef<string | null>(null);

  const cleanup = useCallback(() => {
    window.clearInterval(timers.current.tick);
    cancelAnimationFrame(timers.current.raf ?? 0);
    stream.current?.getTracks().forEach((tr) => tr.stop());
    stream.current = null;
    ctx.current?.close().catch(() => undefined);
    ctx.current = null;
  }, []);

  const stop = useCallback(() => {
    if (rec.current && rec.current.state !== "inactive") rec.current.stop();
  }, []);

  const start = useCallback(async () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    if (!navigator.mediaDevices?.getUserMedia) return dispatch({ type: "denied", reason: "no_mic" });
    dispatch({ type: "request" });
    let s: MediaStream;
    try {
      s = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch (e) {
      const name = (e as DOMException).name;
      return dispatch({ type: "denied", reason: name === "NotFoundError" ? "no_mic" : name === "NotAllowedError" ? "denied" : "error" });
    }
    stream.current = s;
    const chunks: Blob[] = [];
    const mr = new MediaRecorder(s);
    rec.current = mr;
    mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    mr.onstop = () => {
      // floor, not round: the server refuses a sample under 20 000 ms, so 19.6 s must not look long enough
      const secs = Math.floor((performance.now() - timers.current.t0) / 1000);
      const blob = new Blob(chunks, { type: mr.mimeType || "audio/webm" });
      const url = URL.createObjectURL(blob);
      urlRef.current = url;
      cleanup();
      dispatch({ type: "stopped", secs, blob, url });
    };
    // live wave bars
    try {
      const ac = new AudioContext();
      ctx.current = ac;
      const an = ac.createAnalyser();
      an.fftSize = 256;
      ac.createMediaStreamSource(s).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const draw = () => {
        an.getByteTimeDomainData(buf);
        let peak = 0;
        for (const v of buf) peak = Math.max(peak, Math.abs(v - 128) / 128);
        setLevels((old) => [...old.slice(1), Math.min(1, peak * 2.5)]);
        timers.current.raf = requestAnimationFrame(draw);
      };
      draw();
    } catch {
      /* bars are decoration only */
    }
    timers.current.t0 = performance.now();
    mr.start(250);
    dispatch({ type: "started" });
    timers.current.tick = window.setInterval(() => {
      const secs = Math.floor((performance.now() - timers.current.t0) / 1000);
      dispatch({ type: "tick", secs });
      if (mustAutoStop(secs)) stop();
    }, 250);
  }, [cleanup, stop]);

  const reset = useCallback(() => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = null;
    dispatch({ type: "reset" });
  }, []);

  useEffect(() => () => {
    if (rec.current && rec.current.state !== "inactive") {
      rec.current.onstop = null;
      rec.current.stop();
    }
    cleanup();
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
  }, [cleanup]);

  return { state, levels, start, stop, reset };
}
