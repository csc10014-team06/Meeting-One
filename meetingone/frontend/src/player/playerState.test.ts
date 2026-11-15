import { activeSegmentId, initialPlayer, playerReducer, shouldStop, splitQuote, startPosition } from "./playerState";

test("starts 300 ms early, never below 0", () => {
  expect(startPosition(11_800)).toBe(11_500);
  expect(startPosition(100)).toBe(0);
});

test("evidence play stops after end_ms + 300; free play never stops", () => {
  let s = playerReducer(initialPlayer, { type: "clip", clip: { meetingId: "m", startMs: 1000, endMs: 5000 } });
  s = playerReducer(s, { type: "playing", playing: true });
  expect(s.currentMs).toBe(700);
  expect(shouldStop(s, 5200)).toBe(false);
  expect(shouldStop(s, 5300)).toBe(true);
  const free = playerReducer(s, { type: "clip", clip: { meetingId: "m", startMs: 0 } });
  expect(shouldStop({ ...free, playing: true }, 999_999)).toBe(false);
});

test("switching meeting resets the known duration", () => {
  let s = playerReducer(initialPlayer, { type: "clip", clip: { meetingId: "a", startMs: 0 } });
  s = playerReducer(s, { type: "duration", ms: 60_000 });
  expect(playerReducer(s, { type: "clip", clip: { meetingId: "a", startMs: 5 } }).durationMs).toBe(60_000);
  expect(playerReducer(s, { type: "clip", clip: { meetingId: "b", startMs: 5 } }).durationMs).toBe(0);
});

test("active segment and quote highlight", () => {
  const segs = [{ segment_id: "seg_0001", start_ms: 0, end_ms: 1000 }, { segment_id: "seg_0002", start_ms: 1200, end_ms: 3000 }];
  expect(activeSegmentId(segs, 500)).toBe("seg_0001");
  expect(activeSegmentId(segs, 1100)).toBeNull();
  expect(activeSegmentId(segs, 2999)).toBe("seg_0002");
  expect(splitQuote("Mình sẽ gửi bảng trước ngày 26/10.", "gửi bảng")).toEqual(["Mình sẽ ", "gửi bảng", " trước ngày 26/10."]);
  expect(splitQuote("abc", "x")).toBeNull();
});
