import { t } from "@/i18n";
import { FaqSection } from "./FaqSection";

/** v3: the FAQ moved off Home into its own page, linked from the sidebar footer ("Help & FAQ"). */
export function HelpPage() {
  return (
    <>
      <header className="page-head">
        <div><h1 className="page-title">{t.v3.helpTitle}</h1></div>
      </header>
      <FaqSection />
    </>
  );
}
