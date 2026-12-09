import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { meKey, useMe } from "@/api/auth";
import { setUnauthenticatedHandler } from "@/api/client";
import type { User } from "@/api/types";
import { ErrorBox, Spinner } from "@/ui";
import { t } from "@/i18n";

const Ctx = createContext<User | null>(null);

/** Tests and stories: provide a signed-in user without GET /me. */
export const UserProvider = Ctx.Provider;

/** The signed-in user. Only use below <RequireAuth>. */
export function useUser(): User {
  const u = useContext(Ctx);
  if (!u) throw new Error("useUser outside RequireAuth");
  return u;
}

/** In task views your own name shows as "Bạn" / "You" (inline: "bạn" / "you") instead of your display name. Display
 *  only: data, transcript text and evidence quotes keep the real names. Safe outside RequireAuth (then names stay). */
export function useSelfName() {
  const me = useContext(Ctx);
  return <N extends string | null | undefined>(userId: number | null | undefined, name: N, inline = false): N | string =>
    me && userId != null && userId === me.user_id ? (inline ? t.common.youInline : t.common.you) : name;
}

/** Route guard: GET /me returns 401 -> /login (and come back afterwards). */
export function RequireAuth({ children }: { children?: ReactNode }) {
  const me = useMe();
  const loc = useLocation();
  const qc = useQueryClient();
  // any later 401 (expired or revoked session): forget the user, so this guard sends them to /login
  useEffect(() => {
    setUnauthenticatedHandler(() => qc.setQueryData(meKey, null));
    return () => setUnauthenticatedHandler(null);
  }, [qc]);
  if (me.isLoading) return <Spinner label={t.common.loading} />;
  if (me.isError) return <div className="p-10"><ErrorBox error={new Error(t.common.networkError)} onRetry={() => me.refetch()} /></div>;
  if (!me.data) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  return <Ctx.Provider value={me.data}>{children ?? <Outlet />}</Ctx.Provider>;
}

/** Login / sign-up pages: an already signed-in user goes home. */
export function PublicOnly({ children }: { children?: ReactNode }) {
  const me = useMe();
  if (me.isLoading) return <Spinner label={t.common.loading} />;
  if (me.data) return <Navigate to="/" replace />;
  return <>{children ?? <Outlet />}</>;
}
