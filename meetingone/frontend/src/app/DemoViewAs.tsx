import { Card } from "@/ui";
import { t } from "@/i18n";
import { setViewAs, useViewAs, type ViewAs } from "./viewAs";

/** Profile card "Preview as a role": the Participant | Host switch with what it does. It is a screen-only preview
 *  (localStorage), not a profile field, so it saves at once and has no Save button. */
export function ViewAsCard() {
  const view = useViewAs();
  const opts: [ViewAs, string][] = [["participant", t.demo.participant], ["host", t.demo.host]];
  return (
    <Card className="form-card view-as-card">
      <h3>{t.demo.title} <span className="soft-pill">Demo</span></h3>
      <span className="hint">{t.demo.hint}</span>
      <div className="segmented" role="group" aria-label={t.demo.title}>
        {opts.map(([v, label]) => (
          <button key={v} type="button" aria-pressed={view === v} onClick={() => setViewAs(v)}>{label}</button>
        ))}
      </div>
    </Card>
  );
}

/** Sidebar reminder while previewing as a participant (Flags and host actions are hidden), with a one-click way back. */
export function ViewAsPill() {
  const view = useViewAs();
  if (view !== "participant") return null;
  return (
    <div className="view-as-pill" role="status">
      <span><i className="sdot d-warning" aria-hidden="true" />{t.demo.viewing}</span>
      <button type="button" className="link-btn" onClick={() => setViewAs("host")}>{t.demo.back}</button>
    </div>
  );
}
