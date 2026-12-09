import { ApiError } from "@/api/client";
import { t } from "@/i18n";

const num = (v: unknown) => (typeof v === "number" ? v : Number(v) || 0);

/** The upload's error in the user's language, including the shared-server quotas (D18). */
export function uploadErrorText(e: ApiError): string {
  const d = e.details ?? {};
  const s = num(d.retry_after_s);
  const wait = t.newMeeting.waitHours(s < 600 ? 0 : Math.ceil(s / 3600));  // under 10 minutes: "a few minutes"
  switch (e.code) {
    case "unsupported_media_type":
      return t.newMeeting.badType;
    case "file_too_large": // the host may set MAX_UPLOAD_MB: say the server's own limit
      return d.max_mb ? t.newMeeting.tooBigMb(num(d.max_mb)) : t.newMeeting.tooBig;
    case "audio_too_long":
      return t.newMeeting.tooLong(num(d.max_audio_min));
    case "server_storage_full":
      return t.newMeeting.serverFull;
    case "quota_exceeded":
      switch (d.quota) {
        case "meetings_per_day":
          return t.newMeeting.quotaMeetings(num(d.limit), wait);
        case "audio_min_per_day":
          return t.newMeeting.quotaAudio(num(d.limit), wait);
        case "server_audio_min_per_day":
          return t.newMeeting.quotaServer(wait);
        case "storage_mb":
          return t.newMeeting.quotaStorage(num(d.limit));
      }
  }
  return e.message;
}
