import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { LangSwitch, Logo, Wave } from "@/ui";
import { t } from "@/i18n";

/** 01 · Sign in / Sign up / Voice sample: left hero (prototype .auth-left), form on the right. */
export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth-page">
      <div className="auth-left">
        <Link to="/login" className="brand">
          <Logo size={40} />
          <span className="brand-name">{t.app}</span>
        </Link>
        <div className="hero">
          <h1>{t.auth.heroTitle}</h1>
          <p>{t.auth.heroText}</p>
        </div>
        <div className="illus" aria-hidden="true">
          <div className="rec-card">
            <span className="lbl">REC · 14:20</span>
            <Wave bars={40} played={0.35} />
          </div>
          <div className="dash-arrow" />
          <div className="minutes-card">
            <span className="k">{t.auth.illus.kicker}</span>
            <span className="h">{t.auth.illus.title}</span>
            <span className="ln" />
            <span className="ln" style={{ width: "75%" }} />
            <span className="hl"><b>▶ 02:14</b>{t.auth.illus.quote}</span>
            <span className="ln" style={{ width: "60%" }} />
          </div>
          <div className="assign-chip" style={{ left: 150, top: 170 }}>
            <span className="avatar" style={{ background: "#1f7a4d" }}>VY</span><b>Vy</b> · {t.auth.illus.vyTask}
          </div>
          <div className="assign-chip" style={{ left: 196, top: 210 }}>
            <span className="avatar" style={{ background: "#c93a22" }}>NN</span><b>N.Nhật</b> · Benchmark ASR
          </div>
        </div>
        <div className="steps-chips">{t.auth.steps.map((s) => <span key={s}>{s}</span>)}</div>
      </div>
      <div className="auth-right">
        <LangSwitch className="auth-lang" />
        {children}
      </div>
    </div>
  );
}

export function AuthTabs({ mode, signupOpen = true }: { mode: "signin" | "signup"; signupOpen?: boolean }) {
  return (
    <nav className="segmented" aria-label={t.a11y.account}>
      <Link to="/login" aria-current={mode === "signin" ? "page" : undefined}>{t.auth.signIn}</Link>
      {signupOpen && <Link to="/signup" aria-current={mode === "signup" ? "page" : undefined}>{t.auth.signUp}</Link>}
    </nav>
  );
}
