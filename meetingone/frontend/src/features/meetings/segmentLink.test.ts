import { segmentHref } from "./segmentLink";

test("segment links open the transcript tab at one line", () => {
  expect(segmentHref("mtg_abc", "seg_0042")).toBe("/meetings/mtg_abc?tab=transcript&seg=seg_0042");
  expect(segmentHref("a b", "seg/1")).toBe("/meetings/a%20b?tab=transcript&seg=seg%2F1");
});
