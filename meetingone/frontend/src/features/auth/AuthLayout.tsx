import { forwardRef, useState, type InputHTMLAttributes, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Input, LangSwitch } from "@/ui";
import logoUrl from "@/assets/logo.svg";
import bgUrl from "@/assets/login-bg.svg";
import { t } from "@/i18n";

/** Sign in / Sign up / Voice sample (Figma v3 "Login / Default / Ver2"): the confetti field over the whole page, the
 *  brand and one sentence on the left, the form in a white card on the right. */
export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="auth-page">
      <img className="auth-bg" src={bgUrl} width={1440} height={900} alt="" aria-hidden="true" />
      <div className="auth-left">
        <Link to="/login" className="brand">
          <img src={logoUrl} width={32} height={32} alt="" />
          <span className="brand-name">{t.app}</span>
        </Link>
        <div className="hero">
          <h1>{t.fig.loginHero[0]}<br />{t.fig.loginHero[1]}</h1>
          <p>{t.fig.loginLead}</p>
        </div>
        <span className="auth-foot">{t.fig.loginFoot}</span>
      </div>
      <div className="auth-right">
        <LangSwitch className="auth-lang" />
        <main className="auth-box">{children}</main>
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

/** Password input with a "Show / Hide" button, so people can check what they typed on a shared screen. */
export const PasswordInput = forwardRef<HTMLInputElement, Omit<InputHTMLAttributes<HTMLInputElement>, "type">>(
  function PasswordInput(props, ref) {
    const [shown, setShown] = useState(false);
    return (
      <span className="pass-wrap">
        <Input ref={ref} type={shown ? "text" : "password"} {...props} />
        <button type="button" className="pass-toggle" aria-pressed={shown} aria-controls={props.id}
                onClick={() => setShown((s) => !s)}>
          {shown ? t.auth.hidePass : t.auth.showPass}
        </button>
      </span>
    );
  },
);
