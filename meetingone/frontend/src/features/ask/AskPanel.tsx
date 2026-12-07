// OWNER: the Ask member. Content of the "Hỏi đáp" tab (tab added by the contract PR in MeetingPage). Stub until the
// feature lands: use useAsk (api/ask.ts), show citations with useOpenSegment (features/meetings/segmentLink.ts).
import { useState, type FormEvent, type KeyboardEvent } from "react";
import { ApiError } from "@/api/client";
import { useAsk } from "@/api/ask";
import type { AskAnswer, Transcript } from "@/api/types";
import { useOpenSegment } from "@/features/meetings/segmentLink";
import { Button, Card, ErrorBox, Spinner } from "@/ui";
import { t } from "@/strings.vi";

type Exchange = { question: string; result: AskAnswer };

function citationClock(ms: number): string {
  const seconds = Math.floor(Math.max(0, ms) / 1000);
  return `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
}

function askError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return t.ask.transcriptNotReady;
    if (error.status === 429) return t.ask.rateLimited;
    if (error.status === 502) return t.ask.llmFailed;
  }
  return error instanceof Error ? error.message : String(error);
}

export function AskPanel({ meetingId, transcript }: { meetingId: string; transcript?: Transcript }) {
  const [question, setQuestion] = useState("");
  const [lastQuestion, setLastQuestion] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const ask = useAsk(meetingId);
  const openSegment = useOpenSegment();
  const speakerNames = Object.fromEntries((transcript?.speakers ?? []).map((s, i) => [
    s.speaker_id, s.display_name ?? `Người nói ${i + 1}`,
  ]));

  const submit = (value = question) => {
    const clean = value.trim();
    if (!clean || clean.length > 500 || ask.isPending) return;
    setLastQuestion(clean);
    ask.mutate(clean, { onSuccess: (result) => {
      setExchanges((old) => [{ question: clean, result }, ...old].slice(0, 5));
      setQuestion("");
    } });
  };
  const onSubmit = (event: FormEvent) => { event.preventDefault(); submit(); };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); submit(); }
  };

  return (
    <Card className="panel ask-panel">
      <h2>{t.ask.title}</h2>
      <p className="hint">{t.ask.empty}</p>
      <form onSubmit={onSubmit} className="flex flex-col gap-2">
        <textarea className="input" rows={3} maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={onKeyDown} placeholder={t.ask.placeholder} aria-label={t.ask.placeholder} />
        <div className="flex items-center justify-between gap-3">
          <span className="hint" aria-live="polite">{t.ask.charCount(question.length)}</span>
          <Button type="submit" size="sm" busy={ask.isPending} disabled={!question.trim() || question.length > 500}>{t.ask.submit}</Button>
        </div>
      </form>
      {ask.isPending && <Spinner label={t.ask.asking} />}
      {ask.isError && <ErrorBox error={askError(ask.error)} onRetry={() => submit(lastQuestion)} />}
      {exchanges.length > 0 && <section className="ask-history" aria-label={t.ask.recent}>
        <h3>{t.ask.recent}</h3>
        {exchanges.map(({ question: asked, result }, i) => (
          <article className="ask-exchange" key={`${i}-${asked}`}>
            <p className="ask-question">{asked}</p>
            {result.found ? <p className="ask-answer">{result.answer}</p> : (
              <div className="ask-not-found"><b>{t.ask.notFound}</b><p>{t.ask.rephrase}</p></div>
            )}
            {result.citations.length > 0 && <div className="ask-citations">
              {result.citations.map((citation, j) => {
                const speaker = citation.speaker_name ?? speakerNames[citation.speaker_id] ?? t.ask.unknownSpeaker;
                return <button type="button" className="ask-citation" key={`${citation.segment_id}-${j}`}
                  onClick={() => openSegment({ meetingId, segmentId: citation.segment_id, startMs: citation.start_ms,
                    endMs: citation.end_ms, speaker, quote: citation.quote })}>
                  <span className="ask-citation-meta">{t.ask.citation(speaker, citationClock(citation.start_ms))}</span>
                  <span>“{citation.quote}”</span>
                </button>;
              })}
            </div>}
          </article>
        ))}
      </section>}
    </Card>
  );
}
