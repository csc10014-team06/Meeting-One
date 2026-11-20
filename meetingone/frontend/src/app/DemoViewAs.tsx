import { t } from "@/i18n";
import { setViewAs, useViewAs, type ViewAs } from "./viewAs";

/** v2 sidebar box "DEMO · VIEW AS  Participant | Host" (bottom left, above the user card). */
export function DemoViewAs() {
  const view = useViewAs();
  const opts: [ViewAs, string][] = [["participant", t.demo.participant], ["host", t.demo.host]];
  return (
    <div className="demo-box" title={t.demo.hint}>
      <div className="section-label">{t.demo.viewAs}</div>
      <div className="segmented" role="group" aria-label={t.demo.viewAs}>
        {opts.map(([v, label]) => (
          <button key={v} type="button" aria-pressed={view === v} onClick={() => setViewAs(v)}>{label}</button>
        ))}
      </div>
    </div>
  );
}
