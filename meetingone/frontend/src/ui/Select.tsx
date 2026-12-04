import * as RS from "@radix-ui/react-select";
import type { ReactNode } from "react";
import { Icon } from "./Icon";

export type SelectOption = { value: string; label: ReactNode; text?: string; disabled?: boolean };

// Radix does not allow an item with value "": the "nothing chosen" option uses this value internally.
const NONE = "__none__";

/** Radix Select with the prototype's select look (keyboard, typeahead, focus and aria come from Radix).
 *  `value` "" means nothing chosen; pass `emptyLabel` to offer that as an option (for example "Unassigned").
 *  The trigger carries `data-value` so tests can read the chosen value. */
export function Select({ value, onChange, options, emptyLabel, placeholder, className = "", id, disabled, ...aria }: {
  value: string; onChange: (v: string) => void; options: SelectOption[]; emptyLabel?: ReactNode; placeholder?: ReactNode;
  className?: string; id?: string; disabled?: boolean; "aria-label"?: string;
}) {
  const inner = value === "" ? (emptyLabel !== undefined ? NONE : "") : value;
  return (
    <RS.Root value={inner} onValueChange={(v) => onChange(v === NONE ? "" : v)} disabled={disabled}>
      <RS.Trigger id={id} className={`sel ${className}`} aria-label={aria["aria-label"]} data-value={value}>
        <span className="sel-value"><RS.Value placeholder={placeholder ?? emptyLabel} /></span>
        <RS.Icon className="sel-chev"><Chevron /></RS.Icon>
      </RS.Trigger>
      <RS.Portal>
        <RS.Content className="sel-content" position="popper" sideOffset={4} collisionPadding={8}>
          <RS.ScrollUpButton className="sel-scroll"><Chevron up /></RS.ScrollUpButton>
          <RS.Viewport className="sel-viewport">
            {emptyLabel !== undefined && <Item value={NONE} label={emptyLabel} />}
            {options.map((o) => <Item key={o.value} value={o.value} label={o.label} text={o.text} disabled={o.disabled} />)}
          </RS.Viewport>
          <RS.ScrollDownButton className="sel-scroll"><Chevron /></RS.ScrollDownButton>
        </RS.Content>
      </RS.Portal>
    </RS.Root>
  );
}

function Item({ value, label, text, disabled }: { value: string; label: ReactNode; text?: string; disabled?: boolean }) {
  return (
    <RS.Item className="sel-item" value={value} textValue={text} disabled={disabled}>
      <RS.ItemText>{label}</RS.ItemText>
      <RS.ItemIndicator className="sel-check"><Icon name="check" size={14} /></RS.ItemIndicator>
    </RS.Item>
  );
}

function Chevron({ up }: { up?: boolean }) {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"
         strokeLinejoin="round" aria-hidden="true">
      <path d={up ? "m18 15-6-6-6 6" : "m6 9 6 6 6-6"} />
    </svg>
  );
}
