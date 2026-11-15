import { useState } from "react";
import { Link } from "react-router-dom";
import { useUpdateMe } from "@/api/auth";
import { ApiError } from "@/api/client";
import { useVoiceSample } from "@/api/meetings";
import { useUser } from "@/app/AuthProvider";
import { fmtDate } from "@/lib/time";
import { Avatar, Button, Card, Field, Icon, Input, TagsInput, useToast } from "@/ui";
import { t } from "@/strings.vi";

function err(e: unknown) {
  if (!(e instanceof ApiError)) return e ? t.common.networkError : null;
  if (e.status === 409) return t.auth.errNameUsed;
  if (e.details?.field === "current_password") return "Mật khẩu hiện tại không đúng.";
  return e.message;
}

/** 11 · Profile: name, display name, nicknames, password, voice sample. */
export function ProfilePage() {
  const me = useUser();
  const toast = useToast();
  const details = useUpdateMe();
  const password = useUpdateMe();
  const voice = useVoiceSample();
  const [fullName, setFullName] = useState(me.full_name);
  const [displayName, setDisplayName] = useState(me.display_name);
  const [nicknames, setNicknames] = useState<string[]>(me.nicknames);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");

  return (
    <div className="profile-col">
      <h1 className="page-title">{t.profile.title}</h1>
      <div className="profile-id">
        <Avatar name={me.display_name} id={me.user_id} size={56} />
        <div><b>{me.full_name}</b><small>{me.email}</small></div>
      </div>

      <Card className="form-card">
        <h3>{t.profile.details}</h3>
        <div className="grid2">
          <Field label={t.auth.fullName} htmlFor="pfName"><Input id="pfName" value={fullName} onChange={(e) => setFullName(e.target.value)} /></Field>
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

      <Card className="form-card">
        <h3>{t.profile.voice}</h3>
        {voice.data ? (
          <div className="voice-file">
            <Icon name="mic" size={20} />
            <div><b>{t.voice.current}</b><small>{t.voice.seconds(Math.round(voice.data.duration_ms / 1000))} · {fmtDate(voice.data.created_at)}</small></div>
            <Link className="btn btn-outline btn-sm" to="/profile/voice">{t.profile.rerecord}</Link>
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
        <div className="grid2">
          <Field label={t.profile.current} htmlFor="pfCur"><Input id="pfCur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
          <Field label={t.profile.newPass} htmlFor="pfNew" hint={t.auth.passwordHint}><Input id="pfNew" type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} /></Field>
        </div>
        {err(password.error) && <p className="err-text" role="alert">{err(password.error)}</p>}
        <div className="form-foot">
          <Button variant="outline" busy={password.isPending} disabled={!current || next.length < 8}
                  onClick={() => password.mutate({ current_password: current, new_password: next }, { onSuccess: () => { setCurrent(""); setNext(""); toast(t.profile.passSaved); } })}>
            {t.profile.password}
          </Button>
        </div>
      </Card>
    </div>
  );
}
