import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useMe, useSignup } from "@/api/auth";
import { ApiError } from "@/api/client";
import { Button, Field, Input, TagsInput } from "@/ui";
import { t } from "@/i18n";
import { AuthLayout, AuthTabs, PasswordInput } from "./AuthLayout";

const schema = z.object({
  // same limits as the server (backend/schemas/auth.py, which also trims spaces)
  full_name: z.string().trim().min(1).max(100),
  display_name: z.string().trim().min(1).max(40),
  email: z.string().trim().email().max(200),
  password: z.string().max(200).refine((v) => v.trim().length >= 8),
});
type Form = z.infer<typeof schema>;

export function SignupPage() {
  const nav = useNavigate();
  const signup = useSignup();
  const me = useMe();
  const [nicknames, setNicknames] = useState<string[]>([]);
  const { register, handleSubmit, formState } = useForm<Form>({ resolver: zodResolver(schema) });

  if (me.data && signup.isIdle) return <Navigate to="/" replace />;

  let err: string | null = null;
  if (signup.error instanceof ApiError) {
    const field = signup.error.details?.field;
    err = signup.error.status === 409 ? (field === "display_name" ? t.auth.errNameUsed : t.auth.errEmailUsed)
      : signup.error.code === "signup_closed" ? t.auth.errSignupClosed
      : signup.error.status === 429 ? t.auth.errSignupRate : signup.error.message;
  } else if (signup.error) err = t.common.networkError;
  else if (Object.keys(formState.errors).length) err = t.auth.errRequired;

  return (
    <AuthLayout>
      <form className="auth" noValidate
            onSubmit={handleSubmit((v) => signup.mutate({ ...v, nicknames }, { onSuccess: () => nav("/signup/voice", { replace: true }) }))}>
        <AuthTabs mode="signup" />
        <span className="step-label">{t.auth.step1}</span>
        <h2 style={{ marginTop: -10 }}>{t.auth.createAccount}</h2>
        <Field label={t.auth.fullName} htmlFor="suName">
          <Input id="suName" autoComplete="name" autoFocus {...register("full_name")} />
        </Field>
        <Field label={t.auth.displayName} htmlFor="suDisplay" hint={t.auth.displayNameHint}>
          <Input id="suDisplay" maxLength={40} {...register("display_name")} />
        </Field>
        <Field label={t.auth.email} htmlFor="suEmail">
          <Input id="suEmail" type="email" autoComplete="email" {...register("email")} />
        </Field>
        <Field label={t.auth.password} htmlFor="suPass" hint={t.auth.passwordHint}>
          <PasswordInput id="suPass" autoComplete="new-password" {...register("password")} />
        </Field>
        <Field label={t.auth.nicknames} optional={t.auth.nicknamesOpt} htmlFor="suNick" hint={t.auth.nicknamesHint}>
          <TagsInput id="suNick" value={nicknames} onChange={setNicknames} placeholder={t.auth.nicknamesPlaceholder} />
        </Field>
        {err && <p className="err-text" role="alert">{err}</p>}
        <Button type="submit" className="wide" busy={signup.isPending}>{t.auth.continueVoice}</Button>
        <p className="auth-privacy">{t.auth.privacy} {t.auth.storage}</p>
        <p className="alt">{t.auth.haveAccount} <Link className="link-btn" to="/login">{t.auth.signInNow}</Link></p>
      </form>
    </AuthLayout>
  );
}
