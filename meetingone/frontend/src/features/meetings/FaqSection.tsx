import type { Strings } from "@/strings.vi";
import { t } from "@/i18n";

/** Home FAQ: short, true answers about how the app works, as native <details> (keyboard and screen readers for free). */
export function FaqSection({ faq = t.faq }: { faq?: Strings["faq"] }) {
  return (
    <section className="card box" aria-labelledby="hfaq">
      <h2 id="hfaq">{faq.title}</h2>
      {faq.sub && <p className="hint">{faq.sub}</p>}
      {faq.items.map((x) => (
        <details key={x.q} className="faq-item">
          <summary>{x.q}</summary>
          <p>{x.a}</p>
        </details>
      ))}
    </section>
  );
}
