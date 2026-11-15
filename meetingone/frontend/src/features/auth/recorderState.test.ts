import { mustAutoStop, recReducer, type RecState } from "./recorderState";

const blob = new Blob(["x"], { type: "audio/webm" });

test("recording shorter than 20 s is too short and keeps no blob", () => {
  let s: RecState = { kind: "idle" };
  s = recReducer(s, { type: "request" });
  s = recReducer(s, { type: "started" });
  s = recReducer(s, { type: "tick", secs: 12 });
  expect(s).toEqual({ kind: "live", secs: 12 });
  s = recReducer(s, { type: "stopped", secs: 12, blob, url: "blob:1" });
  expect(s).toEqual({ kind: "short", secs: 12 });
});

test("20 s or more is good; 45 s auto-stops", () => {
  const s = recReducer({ kind: "live", secs: 31 }, { type: "stopped", secs: 31, blob, url: "blob:2" });
  expect(s.kind).toBe("good");
  expect(mustAutoStop(44)).toBe(false);
  expect(mustAutoStop(45)).toBe(true);
});

test("denied microphone and ticks outside recording", () => {
  expect(recReducer({ kind: "requesting" }, { type: "denied", reason: "denied" })).toEqual({ kind: "denied", reason: "denied" });
  expect(recReducer({ kind: "idle" }, { type: "tick", secs: 3 })).toEqual({ kind: "idle" });
});
