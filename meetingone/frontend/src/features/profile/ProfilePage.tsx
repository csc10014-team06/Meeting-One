import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useAvatar, useUpdateMe } from "@/api/auth";
import { ApiError } from "@/api/client";
import { useVoiceSample, voiceAudioUrl } from "@/api/meetings";
import { useUser } from "@/app/AuthProvider";
import { squareImage } from "@/lib/squareImage";
import { fmtClock, fmtDate } from "@/lib/time";
import { Avatar, Button, Card, Field, Icon, Input, LangSwitch, PauseIcon, PlayIcon, TagsInput, useToast } from "@/ui";
import { t } from "@/i18n";
import { ViewAsCard } from "@/app/DemoViewAs";

function err(e: unknown) {
  if (!(e instanceof ApiError)) return e ? t.common.networkError : null;
  if (e.status === 409) return t.auth.errNameUsed;
  if (e.details?.field === "current_password") return t.profile.wrongCurrent;
  return e.message;
}

/** Listen back to my own voice sample (owner-only endpoint). */
function SamplePlay() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  useEffect(() => () => audio.current?.pause(), []);
  const toggle = () => {
    if (!audio.current) {
      audio.current = new Audio(voiceAudioUrl());
      audio.current.onended = () => setPlaying(false);
      audio.current.onpause = () => setPlaying(false);
      audio.current.onplay = () => setPlaying(true);
    }
    if (audio.current.paused) void audio.current.play(); else audio.current.pause();
  };
  return (
    <Button variant="outline" size="sm" onClick={toggle}>
      {playing ? <PauseIcon size={10} color="#1c1b18" /> : <PlayIcon size={9} color="#1c1b18" />} {playing ? t.player.pause : t.player.play}
    </Button>
  );
}

/** Profile picture: pick a file, the browser crops it to a square, then upload; or go back to initials. */
function AvatarEdit() {
  const me = useUser();
  const toast = useToast();
  const avatar = useAvatar();
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const pick = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    try {
      const pic = await squareImage(file);
      avatar.mutate(pic, { onSuccess: () => toast(t.profile.avatarSaved), onError: (e) => setError(err(e)) });
    } catch {
      setError(t.profile.avatarBad);
    }
  };
  return (
    <div className="profile-id">
      {/* The controls only show while the pointer (or keyboard focus) is on the picture. */}
      <div className={`avatar-edit ${avatar.isPending ? "busy" : ""}`}>
        <Avatar name={me.display_name} id={me.user_id} src={me.avatar_url} size={56} />
        <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden
               onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
        <button type="button" className="avatar-edit-change" disabled={avatar.isPending}
                aria-label={me.avatar_url ? t.profile.avatarChange : t.profile.avatarAdd}
                title={me.avatar_url ? t.profile.avatarChange : t.profile.avatarAdd} onClick={() => input.current?.click()}>
          <Icon name="edit" size={18} />
        </button>
        {me.avatar_url && (
          <button type="button" className="avatar-edit-remove" disabled={avatar.isPending}
                  aria-label={t.profile.avatarRemove} title={t.profile.avatarRemove}
                  onClick={() => avatar.mutate(null, { onSuccess: () => toast(t.profile.avatarRemoved) })}>
            <Icon name="x" size={12} />
          </button>
        )}
      </div>
      <div>
        <b>{me.full_name}</b><small>{me.email}</small>
        {error && <p className="err-text" role="alert">{error}</p>}
      </div>
    </div>
  );
}

/** 17 · Profile (v3, two columns): identity + picture, name, display name, nicknames; voice sample; password. */
export function ProfilePage() {
  const me = useUser();
  const toast = useToast();
  const details = useUpdateMe();
  const password = useUpdateMe();
  const voice = useVoiceSample(me.has_voice_sample);
  const [fullName, setFullName] = useState(me.full_name);
  const [displayName, setDisplayName] = useState(me.display_name);
  const [nicknames, setNicknames] = useState<string[]>(me.nicknames);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const mismatch = !!again && again !== next;

  return (
    <div className="profile-col">
      <header className="page-head">
        <h1 className="page-title">{t.profile.title}</h1>
        <div className="lang-field"><span className="field-label">{t.lang.label}</span><LangSwitch /></div>
      </header>
      {/* v3 (Figma 17): personal details on the left, voice sample and password on the right */}
      <div className="profile-grid">
      <div className="profile-side">
      <Card className="form-card">
        <AvatarEdit />
        <div className="grid2">
          <Field label={t.auth.fullName} htmlFor="pfName"><Input id="pfName" value={fullName} maxLength={100} onChange={(e) => setFullName(e.target.value)} /></Field>
          <Field label={t.auth.displayName} htmlFor="pfDisplay" hint={t.auth.displayNameHint}><Input id="pfDisplay" value={displayName} maxLength={40} onChange={(e) => setDisplayName(e.target.value)} /></Field>
        </div>
        <Field label={t.auth.nicknames} optional={t.auth.nicknamesOpt} htmlFor="pfNick" hint={t.auth.nicknamesHint}>
          <TagsInput id="pfNick" value={nicknames} onChange={setNicknames} placeholder={t.auth.nicknamesPlaceholder} />
        </Field>
        {err(details.error) && <p className="err-text" role="alert">{err(details.error)}</p>}
        <div className="form-foot">
          <Button busy={details.isPending} disabled={!fullName.trim() || !displayName.trim()}
                  onClick={() => details.mutate({ full_name: fullName.trim(), display_name: displayName.trim(), nicknames }, { onSuccess: () => toast(t.profile.saved) })}>
            {t.common.save}
          </Button>
        </div>
      </Card>
      <ViewAsCard />
      </div>

      <div className="profile-side">
      <Card className="form-card">
        <h3>{t.profile.voice}</h3>
        {voice.data ? (
          <div className="voice-file ok">
            <Icon name="check" size={18} />
            <div><b>{t.profile.onFile}</b><small>{t.profile.recorded(fmtDate(voice.data.created_at), fmtClock(voice.data.duration_ms))}</small></div>
            <SamplePlay />
            <Link className="btn btn-soft btn-sm" to="/profile/voice">{t.profile.rerecord}</Link>
          </div>
        ) : (
          <div className="cta-card banner warn">
            <div>{t.profile.noVoice}</div>
            <Link className="btn btn-dark btn-sm" to="/profile/voice">{t.profile.record}</Link>
          </div>
        )}
      </Card>

      <Card className="form-card">
        <h3>{t.profile.password}</h3>
        <div className="pass-grid">
          <Field label={t.profile.current} htmlFor="pfCur"><Input id="pfCur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
          <Field label={t.profile.newPass} htmlFor="pfNew" hint={t.auth.passwordHint}><Input id="pfNew" type="password" autoComplete="new-password" maxLength={200} value={next} onChange={(e) => setNext(e.target.value)} /></Field>
          <Field label={t.profile.again} htmlFor="pfAgain" error={mismatch ? t.profile.mismatch : null}><Input id="pfAgain" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></Field>
        </div>
        {err(password.error) && <p className="err-text" role="alert">{err(password.error)}</p>}
        <div className="form-foot">
          <Button variant="outline" busy={password.isPending} disabled={!current || next.trim().length < 8 || again !== next}
                  onClick={() => password.mutate({ current_password: current, new_password: next }, { onSuccess: () => { setCurrent(""); setNext(""); setAgain(""); toast(t.profile.passSaved); } })}>
            {t.profile.update}
          </Button>
        </div>
      </Card>
      </div>
      </div>
    </div>
  );
}
