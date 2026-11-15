import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useUserSearch } from "@/api/auth";
import { ApiError } from "@/api/client";
import { keys, uploadMeeting } from "@/api/meetings";
import type { UserBrief } from "@/api/types";
import { useUser } from "@/app/AuthProvider";
import { Avatar, Button, Card, Field, Icon, Input } from "@/ui";
import { t } from "@/strings.vi";

const EXT = [".wav", ".mp3", ".m4a", ".webm"];
const MAX_MB = 200;

function checkFile(f: File): string | null {
  const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
  if (!EXT.includes(ext)) return t.newMeeting.badType;
  if (f.size > MAX_MB * 1024 * 1024) return t.newMeeting.tooBig;
  return null;
}

const mb = (n: number) => `${(n / 1024 / 1024).toFixed(1)} MB`;

/** 03 · New meeting (without the project and Google Meet fields). */
export function NewMeetingPage() {
  const me = useUser();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [title, setTitle] = useState("");
  const [date, setDate] = useState(() => new Date().toLocaleDateString("sv-SE"));
  const [q, setQ] = useState("");
  const [people, setPeople] = useState<UserBrief[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [fileErr, setFileErr] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const search = useUserSearch(q);
  const results = (search.data ?? []).filter((u) => u.user_id !== me.user_id && !people.some((p) => p.user_id === u.user_id));

  const pick = (f: File | undefined) => {
    if (!f) return;
    const e = checkFile(f);
    setFileErr(e);
    setFile(e ? null : f);
    if (!e && !title) setTitle(f.name.replace(/\.[^.]+$/, ""));
  };

  const submit = async () => {
    if (!file) return setFileErr(t.newMeeting.needFile);
    const form = new FormData();
    form.append("file", file);
    form.append("title", title);
    form.append("meeting_date", date);
    form.append("participant_ids", people.map((p) => p.user_id).join(","));
    setErr(null);
    setProgress(0);
    try {
      const m = await uploadMeeting(form, setProgress);
      qc.invalidateQueries({ queryKey: keys.meetings });
      nav(`/meetings/${m.meeting_id}/processing`);
    } catch (e) {
      setProgress(null);
      setErr(e instanceof ApiError ? (e.code === "unsupported_media_type" ? t.newMeeting.badType : e.code === "file_too_large" ? t.newMeeting.tooBig : e.message) : t.common.networkError);
    }
  };

  const uploading = progress !== null;
  return (
    <div className="form-col">
      <div>
        <h1 className="page-title">{t.newMeeting.title}</h1>
        <p className="lead">{t.newMeeting.sub}</p>
      </div>

      <Card className="form-card">
        <h3>{t.newMeeting.info}</h3>
        <div className="grid2">
          <Field label={t.newMeeting.meetingTitle} htmlFor="nmTitle">
            <Input id="nmTitle" value={title} placeholder={t.newMeeting.meetingTitlePh} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={t.newMeeting.date} htmlFor="nmDate">
            <Input id="nmDate" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </Field>
        </div>
      </Card>

      <Card className="form-card">
        <h3>{t.newMeeting.people}</h3>
        <span className="hint">{t.newMeeting.peopleHint}</span>
        <div className="chips">
          <span className="person-chip"><Avatar name={me.display_name} id={me.user_id} size={24} /> {me.display_name} · {t.common.host}</span>
          {people.map((p) => (
            <span key={p.user_id} className="person-chip">
              <Avatar name={p.display_name} id={p.user_id} size={24} /> {p.display_name}
              <button type="button" className="x" aria-label={`Bỏ ${p.display_name}`} onClick={() => setPeople(people.filter((x) => x.user_id !== p.user_id))}>
                <Icon name="x" size={10} />
              </button>
            </span>
          ))}
        </div>
        <Input aria-label={t.newMeeting.peopleSearch} placeholder={t.newMeeting.peopleSearch} value={q} onChange={(e) => setQ(e.target.value)} />
        {results.length > 0 && (
          <div className="people-results">
            {results.map((u) => (
              <button key={u.user_id} type="button" onClick={() => { setPeople([...people, u]); setQ(""); }}>
                <Avatar name={u.display_name} id={u.user_id} />
                <span className="flex-1"><b>{u.display_name}</b> <small>{u.full_name} · {u.email}</small></span>
                <small>{u.has_voice_sample ? t.newMeeting.hasVoice : t.newMeeting.noVoice}</small>
              </button>
            ))}
          </div>
        )}
      </Card>

      <Card className="form-card">
        <h3>{t.newMeeting.audio}</h3>
        {!file ? (
          <div
            className={`dropzone ${over ? "over" : ""}`}
            role="button"
            tabIndex={0}
            onClick={() => input.current?.click()}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]); }}
          >
            <span className="ic"><Icon name="upload" size={22} /></span>
            <b>{t.newMeeting.drop}</b>
            <span className="hint">{t.newMeeting.dropHint}</span>
          </div>
        ) : (
          <div className="file-row">
            <Icon name="file" size={22} />
            <div className="meta">
              <b>{file.name}</b>
              <span className="hint">{mb(file.size)}{uploading ? ` · ${t.newMeeting.uploading(Math.round((progress ?? 0) * 100))}` : ""}</span>
              {uploading && <div className="bar"><i style={{ width: `${Math.round((progress ?? 0) * 100)}%` }} /></div>}
            </div>
            {!uploading && <Button variant="outline" size="sm" onClick={() => setFile(null)}>{t.newMeeting.remove}</Button>}
          </div>
        )}
        <input ref={input} type="file" accept={EXT.join(",")} hidden onChange={(e) => pick(e.target.files?.[0])} />
        {fileErr && <p className="err-text" role="alert">{fileErr}</p>}
      </Card>

      <div className="form-foot">
        <span className="hint">{t.auth.privacy}</span>
        {err && <p className="err-text" role="alert">{err}</p>}
        <Button onClick={submit} busy={uploading} disabled={!file}><Icon name="upload" size={14} /> {t.newMeeting.submit}</Button>
      </div>
    </div>
  );
}
