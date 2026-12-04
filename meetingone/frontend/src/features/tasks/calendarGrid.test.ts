import { byDeadlineDay, monthGrid, monthOf, shiftMonth } from "./calendarGrid";

test("monthGrid starts on Monday and pads the first and last week", () => {
  const weeks = monthGrid({ year: 2026, month: 11 }); // December 2026: the 1st is a Tuesday
  expect(weeks[0]).toEqual([null, "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]);
  expect(weeks.every((w) => w.length === 7)).toBe(true);
  expect(weeks.flat().filter(Boolean)).toHaveLength(31);
  expect(weeks.at(-1)?.[3]).toBe("2026-12-31");
  expect(monthGrid({ year: 2027, month: 1 })).toHaveLength(4); // Feb 2027 starts on a Monday and has 28 days: 4 weeks
});

test("shiftMonth crosses year boundaries; monthOf reads YYYY-MM-DD", () => {
  expect(shiftMonth({ year: 2026, month: 11 }, 1)).toEqual({ year: 2027, month: 0 });
  expect(shiftMonth({ year: 2026, month: 0 }, -1)).toEqual({ year: 2025, month: 11 });
  expect(monthOf("2026-12-04")).toEqual({ year: 2026, month: 11 });
});

test("byDeadlineDay groups by the deadline's day, sorted by time, and skips tasks without one", () => {
  const m = byDeadlineDay([
    { id: 1, deadline: "2026-12-05T23:59" }, { id: 2, deadline: "2026-12-05T09:00" },
    { id: 3, deadline: null }, { id: 4, deadline: "2026-12-06T10:00" }, { id: 5, deadline: "junk" },
  ]);
  expect([...m.keys()].sort()).toEqual(["2026-12-05", "2026-12-06"]);
  expect(m.get("2026-12-05")?.map((x) => x.id)).toEqual([2, 1]);
});
