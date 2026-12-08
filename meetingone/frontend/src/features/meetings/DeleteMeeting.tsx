import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useDeleteMeeting } from "@/api/meetings";
import type { Meeting } from "@/api/types";
import { Button, ErrorBox, Icon, Modal, useToast } from "@/ui";
import { t } from "@/i18n";

/** The server refuses DELETE while the pipeline still runs (409), so the button only shows when it can work. */
export function canDeleteMeeting(m: Pick<Meeting, "my_role" | "status">): boolean {
  return m.my_role === "host" && (m.status === "done" || m.status === "awaiting_speakers" || m.status === "failed");
}

/** Host-only "Delete meeting" button with its confirm dialog (meeting page and the failed-processing card). */
export function DeleteMeetingButton({ m }: { m: Meeting }) {
  const del = useDeleteMeeting(m.meeting_id);
  const nav = useNavigate();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  if (!canDeleteMeeting(m)) return null;
  return (
    <>
      <Button variant="danger-outline" size="sm" onClick={() => setOpen(true)}><Icon name="trash" size={14} /> {t.meeting.delete}</Button>
      <Modal open={open} onOpenChange={setOpen} title={t.meeting.delete} description={t.meeting.deleteConfirm}
             footer={<>
               <Button variant="outline" onClick={() => setOpen(false)}>{t.common.cancel}</Button>
               <Button variant="danger" busy={del.isPending}
                       onClick={() => del.mutate(undefined, { onSuccess: () => { toast(t.meeting.deleted); nav("/", { replace: true }); } })}>
                 {t.common.delete}
               </Button>
             </>}>
        {del.error ? <ErrorBox error={del.error} /> : null}
      </Modal>
    </>
  );
}
