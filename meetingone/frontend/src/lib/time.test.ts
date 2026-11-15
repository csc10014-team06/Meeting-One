import { daysUntil, fmtClock, fmtDeadline, msToSeconds } from "./time";

test("msToSeconds is the only ms -> s conversion", () => {
  expect(msToSeconds(83_400)).toBe(83.4);
  expect(msToSeconds(-5)).toBe(0);
});

test("fmtClock", () => {
  expect(fmtClock(0)).toBe("00:00");
  expect(fmtClock(83_400)).toBe("01:23");
  expect(fmtClock(3_723_000)).toBe("1:02:03");
});

test("deadline: 23:59 (only the day was said, D10) shows the date only", () => {
  expect(fmtDeadline("2026-10-26T23:59")).toBe("T2, 26/10");
  expect(fmtDeadline("2026-11-10T21:00")).toBe("21:00 T3, 10/11");
  expect(fmtDeadline(null)).toBe("Chưa có hạn");
});

test("daysUntil", () => {
  const now = new Date(2026, 10, 16, 15, 0);
  expect(daysUntil("2026-11-16T23:59", now)).toBe(0);
  expect(daysUntil("2026-11-18T09:00", now)).toBe(2);
  expect(daysUntil("2026-11-15T23:59", now)).toBe(-1);
});
