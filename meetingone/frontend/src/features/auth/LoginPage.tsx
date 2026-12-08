import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useLogin } from "@/api/auth";
import { useServerFlags } from "@/api/meetings";
import { ApiError } from "@/api/client";
import { Button, Field, Input } from "@/ui";
import { t } from "@/i18n";
import { AuthLayout, AuthTabs, PasswordInput } from "./AuthLayout";

const schema = z.object({ email: z.string().trim().min(1), password: z.string().min(1) });
type Form = z.infer<typeof schema>;

export function LoginPage() {
  const nav = useNavigate();
  const loc = useLocation();
  const login = useLogin();
  const { register, handleSubmit, formState } = useForm<Form>({ resolver: zodResolver(schema) });
  const from = (loc.state as { from?: string } | null)?.from ?? "/";
  const { signupOpen } = useServerFlags();

  const err = login.error instanceof ApiError
    ? login.error.status === 429 ? t.auth.errRate : login.error.status === 401 ? t.auth.errWrong : login.error.message
    : login.error ? t.common.networkError : Object.keys(formState.errors).length ? t.auth.errEmailPass : null;

  return (
    <AuthLayout>
      <form className="auth" noValidate onSubmit={handleSubmit((v) => login.mutate(v, { onSuccess: () => nav(from, { replace: true }) }))}>
        <AuthTabs mode="signin" signupOpen={signupOpen} />
        <h2>{t.auth.welcome}</h2>
        <p className="sub">{t.auth.welcomeSub}</p>
        <Field label={t.auth.email} htmlFor="siEmail">
          <Input id="siEmail" type="email" autoComplete="username" autoFocus {...register("email")} />
        </Field>
        <Field label={t.auth.password} htmlFor="siPass">
          <PasswordInput id="siPass" autoComplete="current-password" {...register("password")} />
        </Field>
        {err && <p className="err-text" role="alert">{err}</p>}
        <Button type="submit" className="wide" busy={login.isPending}>{t.auth.signIn}</Button>
        {signupOpen && <p className="alt">{t.auth.noAccount} <Link className="link-btn" to="/signup">{t.auth.signUpNow}</Link></p>}
      </form>
    </AuthLayout>
  );
}
