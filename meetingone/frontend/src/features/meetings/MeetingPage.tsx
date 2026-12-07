import { useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useDeleteMeeting, useMeeting, useTranscript } from "@/api/meetings";
import { Banner, Button, ErrorBox, Icon, Modal, Spinner, TabPanel, Tabs, useToast } from "@/ui";
import { t } from "@/strings.vi";
import { MeetingHead, isProcessing } from "./common";
import { TranscriptView } from "./TranscriptView";
import { SummaryTab, TasksTab } from "./DetailTabs";
import { AskPanel } from "@/features/ask/AskPanel";

/** 06 · Details (Summary | Tasks | Transcript) and 09 · Finalized meeting (read-only state). */
export function MeetingPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const meeting = useMeeting(id);
  const m = meeting.data;
  const hasTranscript = !!m && (m.status === "awaiting_speakers" || m.status === "done" || m.status === "summarizing");
  const transcript = useTranscript(id, hasTranscript);
  const del = useDeleteMeeting(id);
  const nav = useNavigate();
  const toast = useToast();
  const [askDelete, setAskDelete] = useState(false);

  if (meeting.isError) return <Navigate to="/" replace />;
  if (!m) return <Spinner label={t.common.loading} />;
  if (isProcessing(m.status) && m.status !== "summarizing") return <Navigate to={`/meetings/${id}/processing`} replace />;
  if (m.status === "failed") return <Navigate to={`/meetings/${id}/processing`} replace />;

  const tabs = [
    ...(m.status === "done" ? [
      { value: "summary", label: t.meeting.tabs.summary },
      { value: "tasks", label: t.meeting.tabs.tasks, count: m.task_counts?.total },
    ] : []),
    { value: "transcript", label: t.meeting.tabs.transcript, count: transcript.data?.segments.length },
    ...(hasTranscript ? [{ value: "ask", label: t.meeting.tabs.ask }] : []),
  ];
  const wanted = params.get("tab");
  const tab = tabs.some((x) => x.value === wanted) ? wanted! : tabs[0].value;
  // ?seg=seg_0042 (Search hits, Ask citations: features/meetings/segmentLink.ts) marks and scrolls to that line
  const focusSegmentId = params.get("seg");

  return (
    <>
      <MeetingHead
        m={m}
        right={m.my_role === "host" ? (
          <div className="flex gap-2">
            <Button variant="danger-outline" onClick={() => setAskDelete(true)}><Icon name="trash" size={14} /> {t.meeting.delete}</Button>
            {m.review_state === "in_review" && <Link className="btn btn-dark" to={`/meetings/${id}/review`}>{t.meeting.review}</Link>}
          </div>
        ) : undefined}
      />
      <Modal open={askDelete} onOpenChange={setAskDelete} title={t.meeting.delete} description={t.meeting.deleteConfirm}
             footer={<>
               <Button variant="outline" onClick={() => setAskDelete(false)}>{t.common.cancel}</Button>
               <Button variant="danger" busy={del.isPending}
                       onClick={() => del.mutate(undefined, { onSuccess: () => { toast(t.meeting.deleted); nav("/", { replace: true }); } })}>
                 {t.common.delete}
               </Button>
             </>}>
        {del.error ? <ErrorBox error={del.error} /> : null}
      </Modal>
      {m.review_state === "confirmed" && <Banner kind="ok">{t.meeting.confirmedBanner}</Banner>}
      {m.review_state === "in_review" && <Banner kind="info">{t.meeting.inReviewBanner}</Banner>}
      <Tabs value={tab} onValueChange={(v) => setParams({ tab: v }, { replace: true })} tabs={tabs}>
        {m.status === "done" && <TabPanel value="summary"><SummaryTab m={m} /></TabPanel>}
        {m.status === "done" && <TabPanel value="tasks"><TasksTab m={m} transcript={transcript.data} /></TabPanel>}
        <TabPanel value="transcript">
          {transcript.isLoading ? <Spinner label={t.common.loading} /> : transcript.isError ? <ErrorBox error={transcript.error} onRetry={() => transcript.refetch()} />
            : transcript.data ? <TranscriptView meetingId={id} transcript={transcript.data} focusSegmentId={focusSegmentId}
                                                 editable={m.my_role === "host" && m.review_state !== "confirmed" && (m.status === "done" || m.status === "awaiting_speakers")} /> : null}
        </TabPanel>
        {hasTranscript && <TabPanel value="ask"><AskPanel meetingId={id} transcript={transcript.data} /></TabPanel>}
      </Tabs>
    </>
  );
}
