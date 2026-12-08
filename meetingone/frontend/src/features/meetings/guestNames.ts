// Guest names (D16) and the plain-words errors of the guest / attach-to-project calls.
import { ApiError } from "@/api/client";
import { t } from "@/i18n";
import { errorText } from "@/api/errorText";

export const MAX_GUESTS = 20;
export const MAX_GUEST_NAME = 60;

/** NFC, trimmed, whitespace collapsed to one space (same cleaning as the backend). */
export const cleanName = (x: string) => x.normalize("NFC").trim().replace(/\s+/g, " ");
/** Compare names case-insensitively (the backend uses casefold()). */
export const foldName = (x: string) => cleanName(x).toLocaleLowerCase();

const CONTROL = /[\p{Cc}\p{Cf}]/u; // control and zero-width / format characters
const LETTER_OR_DIGIT = /[\p{L}\p{N}]/u;

/** Client check of a cleaned guest name; null when it is fine. The server checks again. */
export function guestNameError(name: string): string | null {
  if (!name || name.length > MAX_GUEST_NAME) return t.guests.errName;
  if (CONTROL.test(name) || !LETTER_OR_DIGIT.test(name)) return t.guests.errInvalid;
  return null;
}

const arr = (v: unknown) => (Array.isArray(v) ? v : []);

/** Text for a failed upload-with-guests / add / remove guest call (422 name clash or bad name, 409 guest still in use). */
export function guestError(e: unknown): string | null {
  if (!e) return null;
  if (!(e instanceof ApiError)) return t.common.networkError;
  if (e.status === 422 && (e.details.field === "guest_names" || e.details.field === "display_name"))
    return e.details.name ? t.guests.errDup(String(e.details.name)) : t.guests.errInvalid;
  if (e.status === 409 && (arr(e.details.task_ids).length || arr(e.details.speaker_ids).length))
    return t.guests.inUse(arr(e.details.task_ids).length, arr(e.details.speaker_ids).length);
  return e.message;
}

/** Text for a failed PUT /meetings/{id}/project (403 project_id: the project owner did not take part). */
export function attachError(e: unknown): string | null {
  if (!e) return null;
  if (!(e instanceof ApiError)) return t.common.networkError;
  if (e.status === 403 && e.code === "forbidden" && e.details.field === "project_id") return t.attach.errOwner;
  return errorText(e);
}
