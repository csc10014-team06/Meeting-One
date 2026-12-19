// OWNER: the Ask member. Content of the "Hỏi đáp" tab (tab added by the contract PR in MeetingPage). Stub until the
// feature lands: use useAsk (api/ask.ts), show citations with useOpenSegment (features/meetings/segmentLink.ts).
import { useState, type FormEvent, type KeyboardEvent } from "react";
import { ApiError } from "@/api/client";
import { useAsk } from "@/api/ask";
import type { AskAnswer, Transcript } from "@/api/types";
import { useOpenSegment } from "@/features/meetings/segmentLink";
import { Card, ErrorBox, Icon } from "@/ui";
import { t } from "@/i18n";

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
    s.speaker_id, s.display_name ?? t.speakers.voice(i + 1),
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

  // Figma "Hỏi cuộc họp": a chat column — oldest exchange first, the question as a dark bubble on the right, the
  // answer (with its cited lines as ▸ time pills) on the left, the input pill at the bottom.
  const ordered = [...exchanges].reverse();
  return (
    <Card className="panel ask-panel">
      <h2><span className="ask-mark" aria-hidden="true" />{t.ask.title}</h2>
      <section className="ask-history" aria-label={t.ask.recent} aria-live="polite">
        {!exchanges.length && !ask.isPending && <p className="hint">{t.ask.empty}</p>}
        {ordered.map(({ question: asked, result }, i) => (
          <article className="ask-exchange" key={`${i}-${asked}`}>
            <p className="ask-question">{asked}</p>
            <div className="ask-bubble">
              {result.found ? <p className="ask-answer">{result.answer}</p> : (
                <div className="ask-not-found"><b>{t.ask.notFound}</b><p>{t.ask.rephrase}</p></div>
              )}
              {result.citations.length > 0 && <div className="ask-citations">
                {result.citations.map((citation, j) => {
                  const speaker = citation.speaker_name ?? speakerNames[citation.speaker_id] ?? t.ask.unknownSpeaker;
                  return <button type="button" className="ask-citation" key={`${citation.segment_id}-${j}`} title={`${t.ask.citation(speaker, citationClock(citation.start_ms))}: “${citation.quote}”`}
                    onClick={() => openSegment({ meetingId, segmentId: citation.segment_id, startMs: citation.start_ms,
                      endMs: citation.end_ms, speaker, quote: citation.quote })}>
                    <span className="ask-citation-meta" aria-hidden="true">▸ {citationClock(citation.start_ms)}</span>
                    <span className="sr-only">{t.ask.citation(speaker, citationClock(citation.start_ms))} “{citation.quote}”</span>
                  </button>;
                })}
              </div>}
            </div>
          </article>
        ))}
        {ask.isPending && (
          <article className="ask-exchange">
            <p className="ask-question">{lastQuestion}</p>
            <div className="ask-bubble ask-typing"><span className="dots" aria-hidden="true"><i /><i /><i /></span> {t.ask.asking}</div>
          </article>
        )}
        {ask.isError && <ErrorBox error={askError(ask.error)} onRetry={() => submit(lastQuestion)} />}
      </section>
      <form onSubmit={onSubmit} className="ask-form">
        <textarea rows={1} maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={onKeyDown} placeholder={t.ask.placeholder} aria-label={t.ask.placeholder} />
        <button type="submit" className="ask-send" aria-label={t.ask.submit} disabled={ask.isPending || !question.trim() || question.length > 500}>
          <Icon name="arrow-up" size={18} />
        </button>
      </form>
      <p className="hint ask-note">{t.fig.askNote} <span aria-live="polite">{question.length > 400 ? t.ask.charCount(question.length) : ""}</span></p>
    </Card>
  );
}
