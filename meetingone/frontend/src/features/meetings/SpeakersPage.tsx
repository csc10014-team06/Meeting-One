import { useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { useConfirmSpeakers, useMeeting, useNameSpeaker, useSpeakers } from "@/api/meetings";
import { ApiError } from "@/api/client";
import type { Meeting, Speaker } from "@/api/types";
import { fmtClock } from "@/lib/time";
import { usePlayer } from "@/player/PlayerProvider";
import { Banner, Button, Card, ErrorBox, Input, PlayIcon, PauseIcon, Pill, Select, Spinner, useToast } from "@/ui";
import { t } from "@/strings.vi";
import { MeetingHead } from "./common";

const OTHER = "__other__";

function SpeakerCard({ m, sp, index }: { m: Meeting; sp: Speaker; index: number }) {
  const name = useNameSpeaker(m.meeting_id);
  const toast = useToast();
  const { playSegment, toggle, state } = usePlayer();
  const [otherOpen, setOtherOpen] = useState(!sp.user_id && !!sp.display_name);
  const [other, setOther] = useState(sp.user_id ? "" : sp.display_name ?? "");
  const seg = sp.sample_segment;
  const playing = state.playing && state.clip?.segmentId === seg?.segment_id;
  const value = sp.user_id ? String(sp.user_id) : otherOpen ? OTHER : "";
  const editable = m.my_role === "host";

  const choose = (v: string) => {
    if (v === OTHER) return setOtherOpen(true);
    setOtherOpen(false);
    name.mutate({ speakerId: sp.speaker_id, body: v ? { user_id: Number(v) } : { display_name: null } },
                { onError: (e) => toast(e instanceof ApiError ? e.message : t.common.networkError) });
  };

  return (
    <Card className={`voice ${sp.display_name ? "" : "low"}`}>
      <button
        type="button"
        className="round-play"
        disabled={!seg}
        aria-label={`Nghe Người nói ${index + 1}`}
        onClick={() => (playing ? toggle() : seg && playSegment({ meetingId: m.meeting_id, segmentId: seg.segment_id, startMs: seg.start_ms ?? 0, endMs: seg.end_ms, speaker: sp.display_name ?? `Người nói ${index + 1}`, quote: seg.text }))}
      >
        {playing ? <PauseIcon size={14} color="#1c1b18" /> : <PlayIcon size={14} color="#1c1b18" />}
      </button>
      <div className="voice-main">
        <div className="v">Người nói {index + 1} <span>{t.speakers.talk(fmtClock(sp.talk_time_ms ?? 0), sp.n_segments ?? 0)}</span></div>
        {seg && <q>{seg.text}</q>}
      </div>
      <div className="voice-pick">
        <div className="sugg">
          {sp.named_by === "voice_profile" && sp.match_score != null ? (
            <>{t.speakers.suggested}: <b>{sp.display_name}</b> <Pill tone={sp.match_score >= 0.6 ? "success" : "warning"}>{t.speakers.match(Math.round(sp.match_score * 100))}</Pill></>
          ) : sp.named_by === "reviewer" ? <Pill tone="success">Đã chọn</Pill> : <Pill tone="dashed">{t.common.unknownPerson}</Pill>}
        </div>
        <Select className={value ? "" : "unset"} value={value} disabled={!editable || name.isPending}
                aria-label={`Tên của Người nói ${index + 1}`} onChange={choose} emptyLabel={t.speakers.pick}
                options={[
                  ...m.participants.map((p) => ({ value: String(p.user_id), label: `${p.display_name} · ${p.full_name}`, text: p.display_name })),
                  { value: OTHER, label: t.speakers.other },
                ]} />
        {otherOpen && editable && (
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); name.mutate({ speakerId: sp.speaker_id, body: { display_name: other.trim() || null } }); }}>
            <Input value={other} placeholder={t.speakers.otherPh} onChange={(e) => setOther(e.target.value)} style={{ padding: "8px 10px" }} />
            <Button type="submit" size="sm" busy={name.isPending}>{t.common.save}</Button>
          </form>
        )}
      </div>
    </Card>
  );
}

/** 05 · Name speakers (checkpoint 1). */
export function SpeakersPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const meeting = useMeeting(id);
  const speakers = useSpeakers(id);
  const confirm = useConfirmSpeakers(id);
  if (meeting.isError) return <Navigate to="/" replace />;
  if (!meeting.data || speakers.isLoading) return <Spinner label={t.common.loading} />;
  const m = meeting.data;
  if (speakers.isError) return <ErrorBox error={speakers.error} onRetry={() => speakers.refetch()} />;
  const list = speakers.data ?? [];
  const unnamed = list.filter((s) => !s.display_name).length;
  const canConfirm = m.my_role === "host" && m.status === "awaiting_speakers";

  return (
    <>
      <MeetingHead m={m} />
      <div>
        <h2 className="page-title" style={{ fontSize: 22 }}>{t.speakers.title}</h2>
        <p className="lead">{t.speakers.sub}</p>
      </div>
      {m.my_role !== "host" && <Banner kind="info">{t.speakers.hostOnly}</Banner>}
      <div className="flex flex-col gap-3">
        {list.map((sp, i) => <SpeakerCard key={sp.speaker_id} m={m} sp={sp} index={i} />)}
      </div>
      {canConfirm && (
        <div className={`confirm-bar ${unnamed ? "" : "ok"}`}>
          <span>{unnamed ? t.speakers.unnamed(unnamed) : t.speakers.allNamed}</span>
          <Button busy={confirm.isPending} onClick={() => confirm.mutate(undefined, { onSuccess: () => nav(`/meetings/${id}/processing`) })}>
            {t.speakers.confirm}
          </Button>
        </div>
      )}
    </>
  );
}
