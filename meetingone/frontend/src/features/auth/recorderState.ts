// Voice-sample recorder state machine (pure, unit-tested). Same states as the prototype: idle, live, short, good.
export const MIN_SECONDS = 20;
export const MAX_SECONDS = 45;

export type RecState =
  | { kind: "idle" }
  | { kind: "requesting" }
  | { kind: "denied"; reason: "denied" | "no_mic" | "error" }
  | { kind: "live"; secs: number }
  | { kind: "short"; secs: number }
  | { kind: "good"; secs: number; url: string; blob: Blob };

export type RecEvent =
  | { type: "request" }
  | { type: "denied"; reason: "denied" | "no_mic" | "error" }
  | { type: "started" }
  | { type: "tick"; secs: number }
  | { type: "stopped"; secs: number; blob: Blob; url: string }
  | { type: "reset" };

export function recReducer(s: RecState, e: RecEvent): RecState {
  switch (e.type) {
    case "request":
      return { kind: "requesting" };
    case "denied":
      return { kind: "denied", reason: e.reason };
    case "started":
      return { kind: "live", secs: 0 };
    case "tick":
      return s.kind === "live" ? { kind: "live", secs: e.secs } : s;
    case "stopped":
      // under 20 s: "too short", nothing is uploaded
      return e.secs < MIN_SECONDS ? { kind: "short", secs: e.secs } : { kind: "good", secs: e.secs, url: e.url, blob: e.blob };
    case "reset":
      return { kind: "idle" };
  }
}

/** The recorder stops by itself at 45 s. */
export const mustAutoStop = (secs: number) => secs >= MAX_SECONDS;
