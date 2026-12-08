// OWNER: the Search member. GET /search (docs/openapi.yaml, SearchPage). Change the shape only through a contract PR.
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { SearchPage } from "./types";

export const searchKey = (q: string, offset: number, limit = 20) => ["search", q, offset, limit] as const;

export function useSearch(q: string, offset = 0, limit = 20) {
  const query = q.trim().slice(0, 200); // GET /search: q is at most 200 characters (else 422)
  return useQuery({
    queryKey: searchKey(query, offset, limit),
    queryFn: () => api<SearchPage>("/search", { query: { q: query, limit, offset } }),
    enabled: query.length >= 2,
  });
}
