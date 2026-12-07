// OWNER: the Search member. MSW mock of GET /search (VITE_MOCK=1), following docs/openapi.yaml SearchPage.
import { http, HttpResponse } from "msw";
import transcript001 from "../../../data/samples/meetingone_demo_001.transcript.json";
import type { SearchHit, SnippetPart, Transcript } from "@/api/types";

const A = "/api/v1";
const tr = transcript001 as Transcript;
const fold = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();

/** Splits text around every case/diacritic-insensitive occurrence of q (NFD folding keeps string lengths for Vietnamese). */
function parts(text: string, q: string): SnippetPart[] {
  const hay = fold(text), needle = fold(q), out: SnippetPart[] = [];
  let i = 0;
  for (let j = hay.indexOf(needle); needle && j >= 0; j = hay.indexOf(needle, j + needle.length)) {
    if (j > i) out.push({ text: text.slice(i, j), hit: false });
    out.push({ text: text.slice(j, j + needle.length), hit: true });
    i = j + needle.length;
  }
  if (i < text.length) out.push({ text: text.slice(i), hit: false });
  return out;
}

export const searchHandlers = [
  http.get(`${A}/search`, ({ request }) => {
    const u = new URL(request.url);
    const q = (u.searchParams.get("q") ?? "").trim();
    const limit = Number(u.searchParams.get("limit") ?? 20), offset = Number(u.searchParams.get("offset") ?? 0);
    if (q.length < 2) return HttpResponse.json({ error: { code: "invalid_request", message: "q is too short", details: {} } }, { status: 422 });
    const names = Object.fromEntries(tr.speakers.map((s) => [s.speaker_id, s.display_name]));
    const hits: SearchHit[] = tr.segments.filter((g) => fold(g.text).includes(fold(q))).map((g) => ({
      meeting_id: tr.meeting_id, meeting_title: "Họp chốt hướng MeetingOne (mock)", meeting_date: tr.meeting_date,
      segment_id: g.segment_id, speaker_id: g.speaker_id, speaker_name: names[g.speaker_id] ?? null,
      start_ms: g.start_ms, end_ms: g.end_ms, snippet: parts(g.text, q),
    }));
    return HttpResponse.json({ items: hits.slice(offset, offset + limit), total: hits.length, limit, offset });
  }),
];
