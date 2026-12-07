// OWNER: the Ask member. MSW mock of POST /meetings/{id}/ask (VITE_MOCK=1), following docs/openapi.yaml AskAnswer.
// Keyword match only: the first line sharing a word of 4+ letters with the question is cited; none -> found false.
import { http, HttpResponse, delay } from "msw";
import transcript001 from "../../../data/samples/meetingone_demo_001.transcript.json";
import type { AskAnswer, Transcript } from "@/api/types";

const A = "/api/v1";
const tr = transcript001 as Transcript;

export const askHandlers = [
  http.post(`${A}/meetings/:id/ask`, async ({ request }) => {
    const { question } = (await request.json()) as { question: string };
    await delay(800);
    const words = question.toLowerCase().split(/\s+/).filter((w) => w.length >= 4);
    const g = tr.segments.find((s) => words.some((w) => s.text.toLowerCase().includes(w)));
    const name = (sid: string) => tr.speakers.find((s) => s.speaker_id === sid)?.display_name ?? null;
    const body: AskAnswer = g
      ? { found: true, answer: `Theo cuộc họp: ${g.text}`, citations: [{ segment_id: g.segment_id, quote: g.text, speaker_id: g.speaker_id, speaker_name: name(g.speaker_id), start_ms: g.start_ms, end_ms: g.end_ms }] }
      : { found: false, answer: null, citations: [] };
    return HttpResponse.json(body);
  }),
];
