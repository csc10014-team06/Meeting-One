import * as RT from "@radix-ui/react-tabs";
import type { ReactNode } from "react";

export type TabDef = { value: string; label: ReactNode; count?: number; countTone?: "red" | "pink" };

export function Tabs({ value, onValueChange, tabs, children }: {
  value: string; onValueChange: (v: string) => void; tabs: TabDef[]; children: ReactNode;
}) {
  return (
    <RT.Root value={value} onValueChange={onValueChange} className="flex flex-col gap-5">
      <RT.List className="tabs">
        {tabs.map((tb) => (
          <RT.Trigger key={tb.value} value={tb.value} className={`tab ${value === tb.value ? "active" : ""}`}>
            {tb.label}
            {tb.count !== undefined && <span className={`n ${tb.countTone ?? ""}`}>{tb.count}</span>}
          </RT.Trigger>
        ))}
      </RT.List>
      {children}
    </RT.Root>
  );
}

export const TabPanel = RT.Content;
