// OWNER: the Search member. /search?q= (route added by the contract PR).
import { Fragment, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useSearch } from "@/api/search";
import type { SearchHit } from "@/api/types";
import { useOpenSegment } from "@/features/meetings/segmentLink";
import { fmtClock, fmtDate } from "@/lib/time";
import { t } from "@/strings.vi";
import { Avatar, Button, Card, Empty, ErrorBox, Spinner } from "@/ui";

const PAGE_SIZE = 20;

type MeetingGroup = {
  meetingId: string;
  title: string;
  date: string;
  hits: SearchHit[];
};

function groupByMeeting(hits: SearchHit[]): MeetingGroup[] {
  const groups = new Map<string, MeetingGroup>();
  for (const hit of hits) {
    let group = groups.get(hit.meeting_id);
    if (!group) {
      group = {
        meetingId: hit.meeting_id,
        title: hit.meeting_title || t.search.untitledMeeting,
        date: hit.meeting_date,
        hits: [],
      };
      groups.set(hit.meeting_id, group);
    }
    group.hits.push(hit);
  }
  return Array.from(groups.values());
}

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
  const groups = useMemo(() => groupByMeeting(items), [items]);
  const total = data?.total ?? 0;
  const hasMore = items.length < total;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-xl font-bold">{t.search.title}{q ? `: “${q}”` : ""}</h1>
        {q.length >= 2 && data && <span className="text-sm text-ink-600">{t.search.count(items.length, total)}</span>}
      </div>

      {q.length < 2 && <Empty title={t.search.tooShort} />}

      {q.length >= 2 && isLoading && items.length === 0 && <Spinner label={t.common.loading} />}

      {q.length >= 2 && error && items.length === 0 && (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      )}

      {q.length >= 2 && !isLoading && !error && data && items.length === 0 && (
        <Empty title={t.search.empty} />
      )}

      {groups.map((group) => (
        <Card key={group.meetingId} className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle px-4 py-3">
            <h2 className="font-bold text-ink-900">{group.title}</h2>
            <span className="text-xs font-medium text-ink-600">{fmtDate(group.date)}</span>
          </div>
          <div className="flex flex-col p-2">
            {group.hits.map((hit) => {
              const speakerLabel = hit.speaker_name ?? t.search.unknownSpeaker;
              return (
                <button
                  key={`${hit.meeting_id}:${hit.segment_id}`}
                  type="button"
                  className="t-line"
                  onClick={() => openSegment({
                    meetingId: hit.meeting_id,
                    segmentId: hit.segment_id,
                    startMs: hit.start_ms,
                    endMs: hit.end_ms,
                    speaker: hit.speaker_name,
                  })}
                >
                  <Avatar name={hit.speaker_name} id={hit.speaker_id} />
                  <div className="min-w-0">
                    <span className="who">{speakerLabel}</span>
                    <span className="mono">{fmtClock(hit.start_ms)}</span>
                    <p>
                      {hit.snippet.map((part, idx) => (
                        part.hit
                          ? <mark key={idx} className="q-hl">{part.text}</mark>
                          : <Fragment key={idx}>{part.text}</Fragment>
                      ))}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>
        </Card>
      ))}

      {error && items.length > 0 && <ErrorBox error={error} onRetry={() => void refetch()} />}

      {hasMore && (
        <div className="flex justify-center">
          <Button variant="outline" busy={isFetching} onClick={() => setOffset(items.length)}>
            {t.search.loadMore}
          </Button>
        </div>
      )}
    </div>
  );
}
