// OWNER: the Ask member. Content of the "Hỏi đáp" tab (tab added by the contract PR in MeetingPage). Stub until the
// feature lands: use useAsk (api/ask.ts), show citations with useOpenSegment (features/meetings/segmentLink.ts).
import type { Transcript } from "@/api/types";
import { Card, Empty } from "@/ui";
import { t } from "@/strings.vi";

export function AskPanel({ meetingId, transcript }: { meetingId: string; transcript?: Transcript }) {
  void meetingId;
  void transcript;
  return (
    <Card className="panel">
      <h2>{t.ask.title}</h2>
      <Empty title={t.ask.comingSoon} />
    </Card>
  );
}
