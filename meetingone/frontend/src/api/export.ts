// Meeting export (docs/api-contract.md "Export"): Markdown from the backend; PDF via the print page + browser.
import { useMutation } from "@tanstack/react-query";
import { lang } from "@/i18n";
import { fetchFile } from "./client";

export const EXPORT_SECTIONS = ["summary", "tasks", "transcript"] as const;
export type ExportSection = (typeof EXPORT_SECTIONS)[number];

/** Sections in their fixed document order, as the `include` query value. */
export function includeParam(sections: Iterable<ExportSection>): string {
  const set = new Set(sections);
  return EXPORT_SECTIONS.filter((s) => set.has(s)).join(",");
}

/** Parse `?include=` on the print page: unknown names are ignored; nothing valid -> summary + tasks. */
export function parseInclude(value: string | null): ExportSection[] {
  const wanted = new Set((value ?? "").split(",").map((s) => s.trim()));
  const out = EXPORT_SECTIONS.filter((s) => wanted.has(s));
  return out.length ? out : ["summary", "tasks"];
}

export function printPath(meetingId: string, sections: Iterable<ExportSection>): string {
  return `/meetings/${encodeURIComponent(meetingId)}/print?include=${includeParam(sections)}`;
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
    mutationFn: async (sections: ExportSection[]) => {
      const { blob, fileName } = await fetchFile(`/meetings/${encodeURIComponent(meetingId)}/export.md`,
        { include: includeParam(sections), lang });
      save(blob, fileName ?? `bien-ban-${meetingId}.md`);
    },
  });
}
