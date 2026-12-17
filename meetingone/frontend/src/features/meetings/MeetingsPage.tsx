import { useState } from "react";
import { Link } from "react-router-dom";
import { useMeetingsPage } from "@/api/meetings";
import type { Meeting } from "@/api/types";
import { fmtDate, fmtMinutes } from "@/lib/time";
import { Badge, Button, Empty, ErrorBox, Icon, Spinner } from "@/ui";
import { t } from "@/i18n";
import { meetingLink, statusInfo } from "./common";

const PAGE = 20;

/** One meeting in a list (Figma "Calendar / Past" row): a date tile, title, "project · date · length · role", status. */
export function MeetingRow({ m }: { m: Meeting }) {
  const [label, tone] = statusInfo(m);
  const d = m.meeting_date;
  return (
    <Link className="tl-item" to={meetingLink(m)}>
      <span className="dt"><small>{d ? t.fig.monthShort(Number(d.slice(5, 7))) : ""}</small><b>{d ? d.slice(8, 10) : "–"}</b></span>
      <span className="tl-t">
        <b>{m.title || m.audio?.file_name || m.meeting_id}</b>
        <small>
          {m.project?.name ? `${m.project.name} · ` : ""}{fmtDate(m.meeting_date)}{m.audio?.duration_ms ? ` · ${fmtMinutes(m.audio.duration_ms)}` : ""} · {m.my_role === "host" ? t.common.host : t.common.member}
          {m.is_demo ? ` · ${t.common.demoLabel}` : ""}
        </small>
      </span>
      <Badge tone={tone}>{label}</Badge>
    </Link>
  );
}

/** Every meeting I host or take part in, newest first, 20 per page (GET /meetings with offset). Home only shows the
 *  latest 5, so older meetings outside a project were reachable only through search before this page. */
export function MeetingsPage() {
  const [offset, setOffset] = useState(0);
  const page = useMeetingsPage(offset, PAGE);
  const total = page.data?.total ?? 0;
  return (
    <>
      <header className="page-head">
        <div>
          <h1 className="page-title">{t.meetingsList.title}</h1>
          <p>{t.meetingsList.sub(total)}</p>
        </div>
        <Link className="btn btn-dark" to="/meetings/new"><Icon name="upload-arrow" size={18} /> {t.fig.upload}</Link>
      </header>
      <section className="card pd-card">
        {page.isLoading ? <Spinner label={t.common.loading} />
          : page.isError ? <ErrorBox error={page.error} onRetry={() => page.refetch()} />
          : !page.data?.items.length ? <Empty title={t.home.noMeetings}>{t.home.noMeetingsSub}</Empty>
          : page.data.items.map((m) => <MeetingRow key={m.meeting_id} m={m} />)}
      </section>
      {total > PAGE && (
        <nav className="flex gap-2 items-center" aria-label={t.meetingsList.pages} style={{ marginTop: 12 }}>
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>{t.meetingsList.prev}</Button>
          <span className="hint">{t.meetingsList.range(offset + 1, Math.min(offset + PAGE, total), total)}</span>
          <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>{t.meetingsList.next}</Button>
        </nav>
      )}
    </>
  );
}
