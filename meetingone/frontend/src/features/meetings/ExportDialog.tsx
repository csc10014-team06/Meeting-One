import type { Meeting } from "@/api/types";
import { printPath, useDownloadMarkdown } from "@/api/export";
import { Button, ErrorBox, Modal, useToast } from "@/ui";
import { t } from "@/i18n";

/** Export the minutes: one fixed document (summary as bullet points, tasks by person with deadlines), as a PDF
 *  (print page) or a Markdown file. No options. Only offered once the meeting is done (summary and tasks exist). */
export function ExportDialog({ m, open, onOpenChange }: { m: Meeting; open: boolean; onOpenChange: (o: boolean) => void }) {
  const download = useDownloadMarkdown(m.meeting_id);
  const toast = useToast();
  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t.export.title} description={t.export.sub}
           footer={<>
             <Button variant="outline" onClick={() => window.open(printPath(m.meeting_id), "_blank", "noopener")}>
               {t.export.pdf}
             </Button>
             <Button busy={download.isPending}
                     onClick={() => download.mutate(undefined, { onSuccess: () => { toast(t.export.downloaded); onOpenChange(false); } })}>
               {t.export.markdown}
             </Button>
           </>}>
      {m.review_state !== "confirmed" && <p className="hint">{t.export.draftNote}</p>}
      {download.error ? <ErrorBox error={download.error} /> : null}
    </Modal>
  );
}
