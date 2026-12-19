import { useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { useConfirmSpeakers, useMeeting, useNameSpeaker, useRematchSpeakers, useSpeakers, useTranscript } from "@/api/meetings";
import { ApiError } from "@/api/client";
import type { Meeting, Segment, Speaker } from "@/api/types";
import { fmtClock, fmtMinutes } from "@/lib/time";
import { usePlayer } from "@/player/PlayerProvider";
import { Banner, Button, Card, ErrorBox, Input, PlayIcon, PauseIcon, Pill, Select, Spinner, useToast } from "@/ui";
import { t } from "@/i18n";
import { MeetingHead } from "./common";
import { parsePerson, personValue } from "@/features/review/TaskDialogs";
import { errorText } from "@/api/errorText";

const OTHER = "__other__";
// one colour per voice, as in the v2 "Who spoke when" chart
// Figma brand order: blue, teal, pink, purple, amber, then their deep tones
export const VOICE_COLORS = ["#3d5afe", "#00bfa6", "#ff3d7f", "#8b5cf6", "#ffb300", "#2a3fc4", "#00796a", "#c2185b"];

/** v2 "Who spoke when": one row per voice, a bar wherever that voice speaks. */
export function SpeakerTimeline({ speakers, segments, durationMs }: { speakers: Speaker[]; segments: Segment[]; durationMs: number }) {
  const total = Math.max(durationMs, ...segments.map((g) => g.end_ms), 1);
  return (
    <Card className="timeline">
      <h3>{t.speakers.whoSpoke} <span>· {fmtMinutes(total)} · {t.speakers.oneColor}</span></h3>
      {speakers.map((sp, i) => (
        <div key={sp.speaker_id} className="tl-row" style={{ "--c": VOICE_COLORS[i % VOICE_COLORS.length] } as React.CSSProperties}>
          <span className="who">{t.speakers.voice(i + 1)}</span>
          <span className="tl-track" aria-hidden="true">
            {segments.filter((g) => g.speaker_id === sp.speaker_id).map((g) => (
              <i key={g.segment_id} style={{ left: `${(g.start_ms / total) * 100}%`, width: `max(4px, ${((g.end_ms - g.start_ms) / total) * 100}%)` }} />
            ))}
          </span>
        </div>
      ))}
    </Card>
  );
}

function SpeakerCard({ m, sp, index }: { m: Meeting; sp: Speaker; index: number }) {
  const name = useNameSpeaker(m.meeting_id);
  const toast = useToast();
  const { playSegment, toggle, state } = usePlayer();
  const picked = personValue(sp); // a participant or a guest (D16)
  const [otherOpen, setOtherOpen] = useState(!picked && !!sp.display_name);
  const [other, setOther] = useState(picked ? "" : sp.display_name ?? "");
  const seg = sp.sample_segment;
  const playing = state.playing && state.clip?.segmentId === seg?.segment_id;
  const value = picked || (otherOpen ? OTHER : "");
  // PUT /speakers/{id}: host only, while awaiting_speakers or done, never after confirm (else 409)
  const editable = m.my_role === "host" && m.review_state !== "confirmed" && (m.status === "awaiting_speakers" || m.status === "done");
  const voice = t.speakers.voice(index + 1);

  const choose = (v: string) => {
    if (v === OTHER) return setOtherOpen(true);
    setOtherOpen(false);
    name.mutate({ speakerId: sp.speaker_id, body: parsePerson(v) ?? { display_name: null } },
                { onError: (e) => toast(errorText(e)) });
  };

  const score = sp.match_score != null ? Math.round(sp.match_score * 100) : null;
  return (
    <div className={`voice ${sp.display_name ? "" : "low"}`}>
      <button
        type="button"
        className="round-play"
        disabled={!seg}
        aria-label={t.speakers.listen(voice)}
        onClick={() => (playing ? toggle() : seg && playSegment({ meetingId: m.meeting_id, segmentId: seg.segment_id, startMs: seg.start_ms ?? 0, endMs: seg.end_ms, speaker: sp.display_name ?? voice, quote: seg.text }))}
      >
        {playing ? <PauseIcon size={12} color="#fff" /> : <PlayIcon size={12} color="#fff" />}
      </button>
      <div className="voice-main">
        <div className="v">
          <i className="v-dot" style={{ background: VOICE_COLORS[index % VOICE_COLORS.length] }} />
          {voice} <span>· {t.speakers.spoke(fmtClock(sp.talk_time_ms ?? 0), sp.n_segments ?? 0)}</span>
        </div>
        {seg && <q>{seg.text}</q>}
      </div>
      <div className="voice-pick">
        <Select className={value ? "" : "unset"} value={value} disabled={!editable || name.isPending}
                aria-label={t.speakers.nameOf(voice)} onChange={choose} emptyLabel={t.speakers.pick}
                options={[
                  ...m.participants.map((p) => ({ value: `u:${p.user_id}`, label: `${p.display_name} · ${p.full_name}`, text: p.display_name })),
                  ...m.guests.map((g) => ({ value: `g:${g.guest_id}`, label: `${g.display_name} · ${t.guests.tag}`, text: g.display_name })),
                  { value: OTHER, label: t.speakers.other },
                ]} />
        {otherOpen && editable && (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); name.mutate({ speakerId: sp.speaker_id, body: { display_name: other.trim() || null } },
                                                                                  { onError: (err) => toast(errorText(err)) }); }}>
            <Input value={other} maxLength={60} placeholder={t.speakers.otherPh} aria-label={t.speakers.otherPh} onChange={(e) => setOther(e.target.value)} style={{ padding: "8px 10px" }} />
            <Button type="submit" size="sm" busy={name.isPending}>{t.common.save}</Button>
          </form>
        )}
      </div>
      <div className="sugg">
        {sp.named_by === "voice_profile" && sp.display_name ? (
          <>
            <span>{t.speakers.suggested}: <b>{sp.display_name}</b></span>
            {score != null && <Pill tone={score >= 60 ? "success" : "warning"}>{score >= 60 ? t.speakers.high(score) : t.speakers.low(score)}</Pill>}
          </>
        ) : sp.named_by === "reviewer" ? <Pill tone="success">{t.speakers.chosen}</Pill> : <span className="no-sugg">{t.speakers.noSuggestion}</span>}
      </div>
    </div>
  );
}

/** 05 · Name speakers (checkpoint 1 of 2). */
export function SpeakersPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const meeting = useMeeting(id);
  const speakers = useSpeakers(id);
  const transcript = useTranscript(id);
  const confirm = useConfirmSpeakers(id);
  const rematch = useRematchSpeakers(id);
  const toast = useToast();
  if (meeting.isError) {
    if (meeting.error instanceof ApiError && meeting.error.status === 404) return <Navigate to="/" replace />;
    return <ErrorBox error={meeting.error} onRetry={() => meeting.refetch()} />;
  }
  if (!meeting.data || speakers.isLoading) return <Spinner label={t.common.loading} />;
  const m = meeting.data;
  if (speakers.isError) return <ErrorBox error={speakers.error} onRetry={() => speakers.refetch()} />;
  const list = speakers.data ?? [];
  const unnamed = list.filter((s) => !s.display_name).length;
  const canConfirm = m.my_role === "host" && m.status === "awaiting_speakers";
  const recognised = list.filter((s) => s.named_by === "voice_profile" && s.display_name).length;
  const noSample = m.participants.filter((p) => !p.has_voice_sample).map((p) => p.display_name);

  return (
    <>
      <MeetingHead m={m} step={2} heading={t.speakers.title} lead={t.speakers.lead(list.length)} />
      {m.my_role !== "host" && <Banner kind="info">{t.speakers.hostOnly}</Banner>}
      {canConfirm && (
        <div className={`banner ${recognised === list.length && list.length ? "ok" : "info"} rematch-bar`} role="status">
          <span>
            <b>{t.speakers2.recognised(recognised, list.length)}</b>
            {noSample.length > 0 && <small className="hint" style={{ display: "block" }}>{t.speakers2.noSamples(noSample.join(", "))}</small>}
          </span>
          {recognised < list.length && (
            <Button variant="outline" size="sm" busy={rematch.isPending}
                    onClick={() => rematch.mutate(undefined, {
                      onSuccess: (r) => toast(t.speakers2.rematched(r.matched)),
                      onError: (e) => toast(errorText(e)),
                    })}>
              {rematch.isPending ? t.speakers2.rematching : t.speakers2.rematch}
            </Button>
          )}
        </div>
      )}
      {transcript.data && <SpeakerTimeline speakers={list} segments={transcript.data.segments} durationMs={m.audio?.duration_ms ?? 0} />}
      {/* v3 (Figma 11): one card, a row per voice: listen | sample | name | how it was named */}
      <Card className="voice-list">
        {list.map((sp, i) => <SpeakerCard key={sp.speaker_id} m={m} sp={sp} index={i} />)}
      </Card>
      {canConfirm && (
        <div className={`confirm-bar sticky-bar ${unnamed ? "" : "ok"}`}>
          <span>{unnamed ? t.speakers.unnamed(unnamed) : t.speakers.allNamed}</span>
          <Button busy={confirm.isPending} onClick={() => confirm.mutate(undefined, {
            onSuccess: () => nav(`/meetings/${id}/processing`),
            onError: (e) => toast(errorText(e)),
          })}>
            {t.speakers.confirm}
          </Button>
        </div>
      )}
    </>
  );
}
