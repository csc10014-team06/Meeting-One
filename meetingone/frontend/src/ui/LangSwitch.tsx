import { lang, setLang, t, type Lang } from "@/i18n";

/** Tiếng Việt / English. Switching reloads the page (see i18n.ts). */
export function LangSwitch({ className = "", compact }: { className?: string; compact?: boolean }) {
  const opts: [Lang, string, string][] = [["vi", "VI", t.lang.vi], ["en", "EN", t.lang.en]];
  return (
    <div className={`segmented lang-switch ${compact ? "compact" : ""} ${className}`} role="group" aria-label={t.lang.label}>
      {opts.map(([code, short, full]) => (
        <button key={code} type="button" lang={code} aria-pressed={lang === code} title={full} aria-label={full}
                onClick={() => setLang(code)}>{short}</button>
      ))}
    </div>
  );
}
