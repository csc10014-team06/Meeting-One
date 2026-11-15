import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className = "", ...rest }, ref) {
  return <input ref={ref} className={`input ${className}`} {...rest} />;
});

export function Field({ label, htmlFor, optional, hint, error, children, right }: {
  label: ReactNode; htmlFor?: string; optional?: string; hint?: ReactNode; error?: string | null;
  children: ReactNode; right?: ReactNode;
}) {
  return (
    <div className="field">
      <div className="row-between">
        <label className="field-label" htmlFor={htmlFor}>
          {label} {optional && <span className="opt">{optional}</span>}
        </label>
        {right}
      </div>
      {children}
      {hint && <span className="hint">{hint}</span>}
      {error && <p className="err-text" role="alert">{error}</p>}
    </div>
  );
}
