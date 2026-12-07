// OWNER: the Search member. /search?q= (route added by the contract PR). Stub until the feature lands:
// use useSearch (api/search.ts), draw SnippetPart.hit as <mark>, open a hit with useOpenSegment (segmentLink.ts).
import { useSearchParams } from "react-router-dom";
import { Empty } from "@/ui";
import { t } from "@/strings.vi";

export function SearchPage() {
  const [params] = useSearchParams();
  const q = params.get("q") ?? "";
  return (
    <>
      <h1 className="mb-4 text-xl font-bold">{t.search.title}{q ? `: “${q}”` : ""}</h1>
      <Empty title={t.search.comingSoon} />
    </>
  );
}
