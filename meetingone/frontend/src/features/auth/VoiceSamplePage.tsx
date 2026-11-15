import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useDeleteVoice, useUploadVoice, useVoiceSample, voiceAudioUrl } from "@/api/meetings";
import { ApiError } from "@/api/client";
import { useUser } from "@/app/AuthProvider";
import { fmtDate } from "@/lib/time";
import { Button, Card, Icon, useToast, Wave } from "@/ui";
import { t } from "@/i18n";
import { AuthLayout } from "./AuthLayout";
import { MIN_SECONDS } from "./recorderState";
import { useRecorder } from "./useRecorder";

/** 01 · Voice sample (recording, too short). /signup/voice (step 2 of sign-up) and /profile/voice. */
export function VoiceSamplePage({ fromSignup }: { fromSignup?: boolean }) {
  const nav = useNavigate();
  const toast = useToast();
  const { state, levels, start, stop, reset } = useRecorder();
  const [consent, setConsent] = useState(false);
  const upload = useUploadVoice();
  const me = useUser();
  const current = useVoiceSample(me.has_voice_sample);
  const del = useDeleteVoice();
  const done = fromSignup ? "/" : "/profile";

  const save = () => {
    if (state.kind !== "good") return;
    upload.mutate(state.blob, {
      onSuccess: () => {
        toast(t.voice.saved);
        nav(done, { replace: true });
      },
    });
  };

  const box = (() => {
    switch (state.kind) {
      case "live":
        return { cls: "live", title: `${t.voice.live} · ${t.voice.seconds(state.secs)}`, sub: state.secs < MIN_SECONDS ? `${MIN_SECONDS - state.secs} giây nữa là đủ` : t.voice.idleSub };
      case "short":
        return { cls: "bad", title: `${t.voice.tooShort} (${t.voice.seconds(state.secs)})`, sub: t.voice.tooShortSub };
      case "good":
        return { cls: "good", title: `${t.voice.good} · ${t.voice.seconds(state.secs)}`, sub: t.voice.goodSub };
      case "denied":
        return { cls: "bad", title: state.reason === "no_mic" ? t.voice.noMic : t.voice.micDenied, sub: t.voice.micDeniedSub };
      default:
        return { cls: "", title: t.voice.idle, sub: t.voice.idleSub };
    }
  })();

  const serverErr = upload.error instanceof ApiError ? upload.error.message : upload.error ? t.common.networkError : null;

  const body = (
    <div className="auth" style={fromSignup ? undefined : { maxWidth: 640 }}>
      {fromSignup && <span className="step-label">{t.voice.step2}</span>}
      <h2 style={fromSignup ? { marginTop: -10 } : undefined}>{t.voice.title}</h2>
      <p className="sub">{t.voice.sub}</p>

      {!fromSignup && current.data && (
        <div className="voice-file">
          <div>
            <b>{t.voice.current}</b>
            <small>{t.voice.seconds(Math.round(current.data.duration_ms / 1000))} · {fmtDate(current.data.created_at)}</small>
          </div>
          <audio controls src={voiceAudioUrl()} preload="none" style={{ height: 34 }} />
          <Button variant="danger-outline" size="sm" busy={del.isPending}
                  onClick={() => del.mutate(undefined, { onSuccess: () => toast(t.voice.deleted) })}>
            <Icon name="trash" size={14} /> {t.voice.delete}
          </Button>
        </div>
      )}

      <div className="passage">{t.voice.passage}</div>

      <div className={`recorder ${box.cls}`} aria-live="polite">
        <div className="rec-dot"><i /></div>
        <div className="rec-info">
          <b>{box.title}</b>
          <span>{box.sub}</span>
          {state.kind === "live" && <Wave bars={40} levels={levels} />}
        </div>
        {state.kind === "live" ? (
          <Button onClick={stop}>{t.voice.stop}</Button>
        ) : state.kind === "idle" || state.kind === "requesting" || state.kind === "denied" ? (
          <Button onClick={start} busy={state.kind === "requesting"}>
            <Icon name="mic" size={14} /> {state.kind === "denied" ? t.common.retry : t.voice.start}
          </Button>
        ) : (
          <Button variant="outline" onClick={() => { reset(); start(); }}>{t.voice.again}</Button>
        )}
      </div>

      {state.kind === "good" && (
        <>
          <div className="field">
            <span className="field-label">{t.voice.listen}</span>
            <audio controls src={state.url} style={{ width: "100%" }} />
          </div>
          <label className="consent card" style={{ padding: "14px 16px", fontWeight: 600, lineHeight: 1.45 }}>
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>{t.voice.consent}</span>
          </label>
          {serverErr && <p className="err-text" role="alert">{serverErr}</p>}
          <Button className="wide" disabled={!consent} busy={upload.isPending} onClick={save}>{t.voice.save}</Button>
        </>
      )}
      <p className="auth-privacy">{t.auth.privacy}</p>
      <p className="alt"><Link className="link-btn" to={done}>{fromSignup ? t.voice.skip : t.common.back}</Link></p>
    </div>
  );

  if (fromSignup) return <AuthLayout>{body}</AuthLayout>;
  return (
    <div className="profile-col">
      <div className="crumbs"><Link to="/profile">{t.profile.title}</Link> / {t.profile.voice}</div>
      <Card className="p-6">{body}</Card>
    </div>
  );
}
