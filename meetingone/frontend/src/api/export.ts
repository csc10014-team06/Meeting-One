// Meeting export (docs/api-contract.md "Export"): one fixed document, the summary as bullet points and the tasks
// grouped by person with their deadlines. Markdown comes from the backend; PDF via the print page + the browser.
import { useMutation } from "@tanstack/react-query";
import { lang } from "@/i18n";
import { fetchFile } from "./client";

export function printPath(meetingId: string): string {
  return `/meetings/${encodeURIComponent(meetingId)}/print`;
}

function save(blob: Blob, fileName: string) {
  const href = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export function useDownloadMarkdown(meetingId: string) {
  return useMutation({
    mutationFn: async () => {
      const { blob, fileName } = await fetchFile(`/meetings/${encodeURIComponent(meetingId)}/export.md`, { lang });
      save(blob, fileName ?? `bien-ban-${meetingId}.md`);
    },
  });
}
