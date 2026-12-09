import { t } from "@/i18n";
import { ApiError } from "./client";

/** A server error in the user's language, by its `error.code` (docs/openapi.yaml ErrorBody). The server's own
 *  `message` is English and only shown for a code this table does not know. Upload and quota errors with
 *  details have their own wording (features/meetings/uploadErrors.ts). */
export function errorText(e: unknown): string {
  if (!(e instanceof ApiError)) return t.common.networkError;
  if (e.code === "network_error") return t.common.networkError;
  const known = t.apiErrors as Record<string, string>;
  return known[e.code] ?? e.message;
}
