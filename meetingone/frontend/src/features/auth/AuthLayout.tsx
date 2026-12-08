import { forwardRef, useState, type InputHTMLAttributes, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge, Input, LangSwitch, Logo } from "@/ui";
import { t } from "@/i18n";

/** Sign in / Sign up / Voice sample (v3 "Tinh gọn"): the left column shows the brand, one sentence and one real-looking
 *  task card with its evidence chip (what the product does), the right column holds the form. */
export function AuthLayout({ children }: { children: ReactNode }) {
  const c = t.auth.card;
  return (
    <div className="auth-page">
      <div className="auth-left">
        <Link to="/login" className="brand">
          <Logo size={28} />
          <span className="brand-name">{t.app}</span>
        </Link>
        <div className="hero">
          <Badge tone="danger">{t.auth.badge}</Badge>
          <h1>{t.auth.heroTitle}</h1>
          <p>{t.auth.heroText}</p>
          <div className="auth-card" aria-hidden="true">
            <div className="auth-card-top">
              <b>{c.task}</b>
              <span className="auth-chip">{c.chip}</span>
            </div>
            <span className="auth-ev"><b>▶ 04:12</b>{c.quote}</span>
            <span className="auth-card-status"><i className="sdot d-warning" />{c.status}</span>
          </div>
        </div>
        <ol className="auth-steps">{t.auth.steps.map((s) => <li key={s}>{s}</li>)}</ol>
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
