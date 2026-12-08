import { useState } from "react";
import type { Meeting } from "@/api/types";
import { type ExportSection, printPath, useDownloadMarkdown } from "@/api/export";
import { Button, ErrorBox, Icon, Modal, useToast } from "@/ui";
import { t } from "@/i18n";

/** "Export" button + dialog: pick sections, then download Markdown (backend) or open the print page (PDF). */
export function ExportButton({ m }: { m: Meeting }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}><Icon name="file" size={14} /> {t.export.button}</Button>
      {open && <ExportDialog m={m} open={open} onOpenChange={setOpen} />}
    </>
  );
}

export function ExportDialog({ m, open, onOpenChange }: { m: Meeting; open: boolean; onOpenChange: (o: boolean) => void }) {
  const done = m.status === "done";
  // summary/tasks exist only when the meeting is done; the transcript exists earlier (api-contract "Export")
  const available: ExportSection[] = done ? ["summary", "tasks", "transcript"] : ["transcript"];
  const [picked, setPicked] = useState<Set<ExportSection>>(new Set(done ? ["summary", "tasks"] : ["transcript"]));
  const download = useDownloadMarkdown(m.meeting_id);
  const toast = useToast();
  const sections = available.filter((s) => picked.has(s));
  const none = sections.length === 0;
  const toggle = (s: ExportSection) => setPicked((p) => {
    const n = new Set(p);
    if (n.has(s)) n.delete(s); else n.add(s);
    return n;
  });

  return (
    <Modal open={open} onOpenChange={onOpenChange} title={t.export.title} description={t.export.sub}
           footer={<>
             <Button variant="outline" disabled={none}
                     onClick={() => window.open(printPath(m.meeting_id, sections), "_blank", "noopener")}>
               {t.export.pdf}
             </Button>
             <Button busy={download.isPending} disabled={none}
                     onClick={() => download.mutate(sections, { onSuccess: () => { toast(t.export.downloaded); onOpenChange(false); } })}>
               {t.export.markdown}
             </Button>
           </>}>
      <fieldset className="flex flex-col gap-2" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="sr-only">{t.export.title}</legend>
        {available.map((s) => (
          <label key={s} className="flex gap-3 items-center" style={{ cursor: "pointer" }}>
            <input type="checkbox" checked={picked.has(s)} onChange={() => toggle(s)} />
            <span>{t.export[s]}</span>
          </label>
        ))}
      </fieldset>
      {none && <p className="err-text" role="alert">{t.export.pickOne}</p>}
      {m.review_state !== "confirmed" && <p className="hint" style={{ marginTop: 12 }}>{t.export.draftNote}</p>}
      {download.error ? <ErrorBox error={download.error} /> : null}
    </Modal>
  );
}
