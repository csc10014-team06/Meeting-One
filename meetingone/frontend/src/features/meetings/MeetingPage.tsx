import { useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { useMeeting, useTranscript } from "@/api/meetings";
import { ApiError } from "@/api/client";
import { Banner, Button, ErrorBox, Icon, Menu, Spinner, TabPanel, Tabs } from "@/ui";
import { t } from "@/i18n";
import { MeetingHead, isProcessing } from "./common";
import { TranscriptView } from "./TranscriptView";
import { SummaryTab, TasksTab } from "./DetailTabs";
import { ExportDialog } from "./ExportDialog";
import { DeleteMeetingDialog, canDeleteMeeting } from "./DeleteMeeting";
import { AskPanel } from "@/features/ask/AskPanel";
import { ExportBanner } from "./TrelloExport";

/** 06 · Details (Summary | Tasks | Transcript) and 09 · Finalized meeting (read-only state). */
export function MeetingPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const meeting = useMeeting(id);
  const m = meeting.data;
  const hasTranscript = !!m && (m.status === "awaiting_speakers" || m.status === "done" || m.status === "summarizing");
  const transcript = useTranscript(id, hasTranscript);
  const [dialog, setDialog] = useState<"export" | "delete" | null>(null);

  // gone or not yours -> Home; any other error (offline, server) stays here with a retry
  if (meeting.isError) {
    if (meeting.error instanceof ApiError && meeting.error.status === 404) return <Navigate to="/" replace />;
    return <ErrorBox error={meeting.error} onRetry={() => meeting.refetch()} />;
  }
  if (!m) return <Spinner label={t.common.loading} />;
  if (isProcessing(m.status) && m.status !== "summarizing") return <Navigate to={`/meetings/${id}/processing`} replace />;
  if (m.status === "failed") return <Navigate to={`/meetings/${id}/processing`} replace />;

  // v3 order (Figma Meeting Detail): Summary, Tasks, Transcript; Ask is the side panel
  const done = m.status === "done";
  const tabs = [
    ...(done ? [{ value: "summary", label: t.meeting.tabs.summary }] : []),
    ...(done ? [{ value: "tasks", label: t.meeting.tabs.tasks, count: m.task_counts ? (m.task_counts.total ?? 0) - (m.task_counts.rejected ?? 0) : undefined }] : []),
    { value: "transcript", label: t.meeting.tabs.transcript },
  ];
  const wanted = params.get("tab");
  const tab = tabs.some((x) => x.value === wanted) ? wanted! : tabs[0].value;
  // ?seg=seg_0042 (Search hits, Ask citations: features/meetings/segmentLink.ts) marks and scrolls to that line
  const focusSegmentId = params.get("seg");

  return (
    <>
      <MeetingHead
        m={m}
        right={(
          <>
            {m.my_role === "host" && m.review_state === "in_review" && <Link className="btn btn-dark btn-sm" to={`/meetings/${id}/review`}>{t.meeting.review}</Link>}
            {/* Export is the everyday action, so it is a plain button; the ⋯ menu only holds Delete, for the host */}
            {done && (
              <Button variant="outline" size="sm" onClick={() => setDialog("export")}>
                <Icon name="download" size={14} /> {t.export.button}
              </Button>
            )}
            {canDeleteMeeting(m) && (
              <Menu label={t.v3.more} items={[{ label: t.meeting.delete, danger: true, onSelect: () => setDialog("delete") }]} />
            )}
          </>
        )}
      />
      {dialog === "export" && <ExportDialog m={m} open onOpenChange={(o) => !o && setDialog(null)} />}
      <DeleteMeetingDialog m={m} open={dialog === "delete"} onOpenChange={(o) => setDialog(o ? "delete" : null)} />
      {/* the host already has the "Review" button in the header; the banner tells participants why tasks are hidden */}
      {m.review_state === "in_review" && m.my_role !== "host" && <Banner kind="info">{t.meeting.inReviewBanner}</Banner>}
      <ExportBanner m={m} />
      <div className={hasTranscript ? "md-grid" : undefined}>
      <div className="md-main">
      <Tabs value={tab} onValueChange={(v) => setParams({ tab: v }, { replace: true })} tabs={tabs}>
        {done && <TabPanel value="summary"><SummaryTab m={m} /></TabPanel>}
        {done && <TabPanel value="tasks"><TasksTab m={m} transcript={transcript.data} /></TabPanel>}
        <TabPanel value="transcript">
          {transcript.isLoading ? <Spinner label={t.common.loading} /> : transcript.isError ? <ErrorBox error={transcript.error} onRetry={() => transcript.refetch()} />
            : transcript.data ? <TranscriptView meetingId={id} transcript={transcript.data} readOnly={m.review_state === "confirmed"}
                                                 focusSegmentId={focusSegmentId}
                                                 editable={m.my_role === "host" && m.review_state !== "confirmed" && (m.status === "done" || m.status === "awaiting_speakers")} /> : null}
        </TabPanel>
      </Tabs>
      </div>
      {/* Figma: "Ask the meeting" sits beside the tabs instead of being one of them */}
      {hasTranscript && <aside className="md-side" aria-label={t.meeting.tabs.ask}><AskPanel meetingId={id} transcript={transcript.data} /></aside>}
      </div>
    </>
  );
}
