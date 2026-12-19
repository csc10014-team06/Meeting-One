// OWNER: the Search member. /search?q= (route added by the contract PR).
import { Fragment, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useSearch } from "@/api/search";
import type { SearchHit } from "@/api/types";
import { useOpenSegment } from "@/features/meetings/segmentLink";
import { fmtClock, fmtDate } from "@/lib/time";
import { t } from "@/i18n";
import { Button, Empty, ErrorBox, PlayIcon, Spinner } from "@/ui";
import { initials } from "@/ui/Avatar";

const PAGE_SIZE = 20;

export function SearchPage() {
  const [params] = useSearchParams();
  const q = (params.get("q") ?? "").trim();
  const [offset, setOffset] = useState(0);
  const [loaded, setLoaded] = useState<{ query: string; items: SearchHit[] }>({ query: q, items: [] });
  const openSegment = useOpenSegment();

  useEffect(() => {
    setOffset(0);
    setLoaded({ query: q, items: [] });
  }, [q]);

  const { data, isLoading, isFetching, error, refetch } = useSearch(q, offset, PAGE_SIZE);

  useEffect(() => {
    if (!data) return;
    setLoaded((prev) => {
      if (prev.query !== q || data.offset === 0) return { query: q, items: data.items };
      const seen = new Set(prev.items.map((h) => `${h.meeting_id}:${h.segment_id}`));
      const next = data.items.filter((h) => !seen.has(`${h.meeting_id}:${h.segment_id}`));
      return { query: q, items: [...prev.items, ...next] };
    });
  }, [data, q]);

  const items = loaded.query === q ? loaded.items : [];
  const total = data?.total ?? 0;
  const hasMore = items.length < total;
  // consecutive hits of the same meeting share one card
  const groups: { items: SearchHit[] }[] = [];
  for (const hit of items) {
    const last = groups[groups.length - 1];
    if (last && last.items[0].meeting_id === hit.meeting_id) last.items.push(hit);
    else groups.push({ items: [hit] });
  }

  return (
    <div className="flex flex-col gap-4">
      {/* v3 (Figma 16): title, the query and the count under it; one card per spoken line */}
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.search.title}</h1>
          {q && <p>“{q}”{q.length >= 2 && data ? ` · ${t.search.count(items.length, total)}` : ""}</p>}
        </div>
      </header>

      {q.length < 2 && <Empty title={t.search.tooShort} />}

      {q.length >= 2 && isLoading && items.length === 0 && <Spinner label={t.common.loading} />}

      {q.length >= 2 && error && items.length === 0 && (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      )}

      {q.length >= 2 && !isLoading && !error && data && items.length === 0 && (
        <Empty title={t.search.empty} />
      )}

      {/* Figma "Search / Results": one card per meeting (hits are grouped while they come in order), one row per line */}
      <div className="hits">
        {groups.map((g) => (
          <section key={`${g.items[0].meeting_id}:${g.items[0].segment_id}`} className="card hit-group">
            <header className="hit-top">
              <span className="hit-av" aria-hidden="true">{initials(g.items[0].meeting_title || "?")}</span>
              <span className="hit-head">
                <b>{g.items[0].meeting_title || t.search.untitledMeeting}</b>
                <small><span className="hit-date">{fmtDate(g.items[0].meeting_date)}</span> · {t.fig.hitsN(g.items.length)}</small>
              </span>
            </header>
            {g.items.map((hit) => (
              <button
                key={`${hit.meeting_id}:${hit.segment_id}`}
                type="button"
                className="hit"
                onClick={() => openSegment({
                  meetingId: hit.meeting_id,
                  segmentId: hit.segment_id,
                  startMs: hit.start_ms,
                  endMs: hit.end_ms,
                  speaker: hit.speaker_name,
                })}
              >
                <span className="hit-time">{fmtClock(hit.start_ms)}</span>
                <span className="hit-body">
                  <span className="hit-who">{hit.speaker_name ?? t.search.unknownSpeaker}</span>
                  <span className="hit-text">
                    {hit.snippet.map((part, idx) => (
                      part.hit
                        ? <mark key={idx} className="q-hl">{part.text}</mark>
                        : <Fragment key={idx}>{part.text}</Fragment>
                    ))}
                  </span>
                </span>
                <span className="hit-play" aria-hidden="true"><PlayIcon size={10} color="currentColor" /></span>
              </button>
            ))}
          </section>
        ))}
      </div>

      {error && items.length > 0 && <ErrorBox error={error} onRetry={() => void refetch()} />}

      {hasMore && (
        <div className="flex">
          <Button variant="outline" busy={isFetching} onClick={() => setOffset(items.length)}>
            {t.search.loadMore}
          </Button>
        </div>
      )}
    </div>
  );
}
