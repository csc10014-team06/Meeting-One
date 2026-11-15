import type { ReactNode } from "react";
import type { Meeting } from "@/api/types";
import type { TabDef } from "@/ui";

/** Summary and Tasks tabs of the meeting page (filled in by the review feature). */
export const meetingTabs: { tabs: (m: Meeting) => TabDef[]; render: (m: Meeting, tab: string) => ReactNode } = {
  tabs: () => [],
  render: () => null,
};
