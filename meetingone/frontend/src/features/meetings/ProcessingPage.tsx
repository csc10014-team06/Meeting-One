import { useEffect } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { keys, useMeeting, useMeetingStatus, useRetry } from "@/api/meetings";
import { Button, Card, ErrorBox, Icon, Spinner, Wave } from "@/ui";
import { t } from "@/strings.vi";
import { MeetingHead } from "./common";

// step index reached by each status (steps: uploaded, diarizing, transcribing, naming, summarizing, host review)
const STEP: Record<string, number> = { queued: 1, diarizing: 1, transcribing: 2, awaiting_speakers: 3, summarizing: 4, done: 5 };

/** 04 · Processing status, Error + Retry. Polls every 2.5 s. */
export function ProcessingPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const meeting = useMeeting(id);
  const status = useMeetingStatus(id);
  const retry = useRetry(id);
  const st = status.data;

  useEffect(() => {
    // status moved on: refresh the meeting (and the sidebar list)
    if (st) {
      qc.invalidateQueries({ queryKey: keys.meeting(id), exact: true });
      qc.invalidateQueries({ queryKey: keys.meetings });
    }
  }, [st?.status, id, qc]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (st?.status === "done") nav(`/meetings/${id}`, { replace: true });
  }, [st?.status, id, nav]);

  if (meeting.isError) return <Navigate to="/" replace />;
  if (!meeting.data || !st) return <Spinner label={t.common.loading} />;
  const m = meeting.data;
  const isHost = m.my_role === "host";
  const failed = st.status === "failed";
  const reached = failed ? -1 : STEP[st.status] ?? 0;
  // which step failed, from how far the progress got (speech 0-75 %, LLM 75-99 %)
  const failStep = !failed ? -1 : st.progress >= 75 ? 4 : st.progress >= 20 ? 2 : 1;

  return (
    <>
      <MeetingHead m={m} />
      <div>
        <h2 className="page-title" style={{ fontSize: 22 }}>{t.processing.title}</h2>
        <p className="lead">{t.processing.sub}</p>
      </div>

      {failed && (
        <div className="fail-card" role="alert">
          <Icon name="warn" size={22} />
          <div>
            <b>{t.processing.failed}</b> · <code>{st.error?.code}</code>
            <br />{st.error?.message}
            {isHost && <><br /><small>{t.processing.retryHint}</small></>}
          </div>
          {isHost && <Button busy={retry.isPending} onClick={() => retry.mutate(undefined, { onSuccess: () => status.refetch() })}>{t.processing.retry}</Button>}
        </div>
      )}

      {st.status === "awaiting_speakers" && (
        <div className="cta-card banner warn">
          <div>{isHost ? t.processing.namingCta : t.processing.waitHost}</div>
          {isHost && <Link className="btn btn-dark" to={`/meetings/${id}/speakers`}>{t.processing.namingGo}</Link>}
        </div>
      )}

      <div className="proc-grid">
        <Card className="steps">
          {t.processing.steps.map((label, i) => {
            const cls = failed ? (i < failStep ? "done" : i === failStep ? "fail" : "todo")
              : i < reached ? "done" : i === reached ? (st.status === "awaiting_speakers" && i === 3 ? "wait" : i === 5 ? "done" : "run") : "todo";
            return (
              <div key={label} className={`step ${cls}`}>
                <span className="dot">{cls === "done" ? <Icon name="check" size={16} /> : cls === "run" ? <i /> : cls === "fail" ? <Icon name="x" size={16} /> : i + 1}</span>
                <div>
                  <b>{label}</b>
                  {cls === "run" && <span>{st.status_message || ""} {st.stage_progress != null ? `· ${st.stage_progress}%` : ""}</span>}
                  {cls === "wait" && <span>{isHost ? t.processing.namingCta : t.processing.waitHost}</span>}
                  {cls === "fail" && <span>{st.error?.message}</span>}
                </div>
              </div>
            );
          })}
        </Card>
        <Card className="live-card">
          <h3>{st.progress}%</h3>
          <div className="bar"><i style={{ width: `${st.progress}%` }} /></div>
          <Wave bars={48} played={st.progress / 100} height={46} />
          <span className="hint">{m.audio?.file_name}</span>
          {status.isError && <ErrorBox error={status.error} onRetry={() => status.refetch()} />}
        </Card>
      </div>
    </>
  );
}
