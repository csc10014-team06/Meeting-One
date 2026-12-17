import { useEffect } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { keys, useMeeting, useMeetingStatus, useRetry } from "@/api/meetings";
import { ApiError } from "@/api/client";
import { Button, Card, ErrorBox, Icon, Spinner, Wave, useToast } from "@/ui";
import { t } from "@/i18n";
import { MeetingHead } from "./common";
import { DeleteMeetingButton } from "./DeleteMeeting";
import { errorText } from "@/api/errorText";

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
  const toast = useToast();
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

  if (meeting.isError) {
    if (meeting.error instanceof ApiError && meeting.error.status === 404) return <Navigate to="/" replace />;
    return <ErrorBox error={meeting.error} onRetry={() => meeting.refetch()} />;
  }
  if (!meeting.data || !st) return <Spinner label={t.common.loading} />;
  const m = meeting.data;
  const isHost = m.my_role === "host";
  const failed = st.status === "failed";
  const reached = failed ? -1 : STEP[st.status] ?? 0;
  // which step failed, from how far the progress got (speech 0-75 %, LLM 75-99 %)
  const failStep = !failed ? -1 : st.progress >= 75 ? 4 : st.progress >= 20 ? 2 : 1;

  const stepState = (i: number) => failed ? (i < failStep ? "done" : i === failStep ? "fail" : "todo")
    : i < reached ? "done" : i === reached ? (st.status === "awaiting_speakers" && i === 3 ? "wait" : i === 5 ? "done" : "run") : "todo";
  const states = t.processing.steps.map((_, i) => stepState(i));
  const currentIdx = Math.max(0, states.findIndex((c) => c === "run" || c === "wait" || c === "fail"));
  const sub: Record<string, string> = { done: t.processing.stDone, run: t.processing.stRunning, todo: t.processing.stTodo, fail: t.processing.stFailed, wait: t.processing.stWaiting };

  return (
    <>
      <MeetingHead m={m} step={1} crumb={t.processing.crumb} />
      <div className="banner info proc-info"><Icon name="info" size={16} /> {t.processing.leave}</div>

      {st.status === "awaiting_speakers" && (
        <div className="cta-card banner warn">
          <div>{isHost ? t.processing.namingCta : t.processing.waitHost}</div>
          {isHost && <Link className="btn btn-dark" to={`/meetings/${id}/speakers`}>{t.processing.namingGo}</Link>}
        </div>
      )}

      <div className="proc-grid">
        <div className="flex flex-col gap-4">
          <Card className="steps">
            {t.processing.steps.map((label, i) => {
              const cls = states[i];
              return (
                <div key={label} className={`step ${cls}`}>
                  <span className="dot">{cls === "done" ? <Icon name="check" size={16} /> : cls === "run" ? <i /> : cls === "fail" ? <Icon name="warn" size={16} /> : i + 1}</span>
                  <div>
                    <b>{label}</b>
                    <span>
                      {sub[cls]}
                      {cls === "run" && st.status_message ? ` · ${st.status_message}` : ""}
                      {cls === "run" && st.stage_progress != null ? ` · ${st.stage_progress}%` : ""}
                    </span>
                  </div>
                </div>
              );
            })}
          </Card>
          {failed && (
            <div className="fail-card" role="alert">
              <div>
                <b>{t.processing.failedStep(t.processing.steps[failStep] ?? "")}</b>
                <p>{st.error ? (t.apiErrors as Record<string, string>)[st.error.code] ?? st.error.message : null} <code>{st.error?.code}</code></p>
                <p>{t.processing.fileKept}{isHost ? ` ${t.processing.retryHint}` : ""}</p>
              </div>
              {isHost && (
                <div className="flex gap-2">
                  <DeleteMeetingButton m={{ ...m, status: "failed" }} />
                  <Button busy={retry.isPending}
                          onClick={() => retry.mutate(undefined, {
                            onSuccess: () => status.refetch(),
                            onError: (e) => toast(errorText(e)),
                          })}>{t.processing.retry}</Button>
                </div>
              )}
            </div>
          )}
        </div>
        <Card className="live-card">
          <h3>{t.processing.steps[currentIdx]}</h3>
          <span className="hint">{t.processing.stepOf(currentIdx + 1, t.processing.steps.length)} · {st.progress}%</span>
          <Wave bars={48} played={st.progress / 100} height={46} />
          <span className="hint">{m.audio?.file_name}</span>
          {status.isError && <ErrorBox error={status.error} onRetry={() => status.refetch()} />}
        </Card>
      </div>
    </>
  );
}
