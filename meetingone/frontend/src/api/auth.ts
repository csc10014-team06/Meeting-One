import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "./client";
import type { User, UserBrief } from "./types";

export const meKey = ["me"] as const;

export function useMe() {
  return useQuery({
    queryKey: meKey,
    queryFn: async () => {
      try {
        return await api<User>("/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
    retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
  });
}

export type SignupBody = { email: string; password: string; full_name: string; display_name: string; nicknames: string[] };

export function useSignup() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: SignupBody) => api<User>("/auth/signup", { json: b }),
    onSuccess: (u) => qc.setQueryData(meKey, u),
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { email: string; password: string }) => api<User>("/auth/login", { json: b }),
    onSuccess: (u) => {
      qc.clear();
      qc.setQueryData(meKey, u);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSettled: () => {
      qc.clear();
      qc.setQueryData(meKey, null);
    },
  });
}

export function useUpdateMe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: Partial<{ full_name: string; display_name: string; nicknames: string[]; current_password: string; new_password: string; trello_username: string | null }>) =>
      api<User>("/me", { method: "PATCH", json: b }),
    onSuccess: (u) => qc.setQueryData(meKey, u),
  });
}

/** Set (a square picture from lib/squareImage) or remove my profile picture. Every list that shows people carries
 *  their avatar_url, so all cached queries are refreshed. */
export function useAvatar() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (pic: Blob | null) => {
      if (!pic) return api<User>("/me/avatar", { method: "DELETE" });
      const form = new FormData();
      form.append("file", pic, pic.type === "image/webp" ? "avatar.webp" : "avatar.jpg");
      return api<User>("/me/avatar", { method: "PUT", form });
    },
    onSuccess: (u) => {
      qc.setQueryData(meKey, u);
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== meKey[0] });
    },
  });
}

export function useUserSearch(q: string) {
  return useQuery({
    queryKey: ["users", q],
    queryFn: () => api<{ items: UserBrief[] }>("/users", { query: { q, limit: 8 } }).then((r) => r.items),
    staleTime: 10_000,
  });
}
