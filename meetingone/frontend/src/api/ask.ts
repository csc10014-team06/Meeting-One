// OWNER: the Ask member. POST /meetings/{id}/ask (docs/openapi.yaml, AskRequest -> AskAnswer).
import { useMutation } from "@tanstack/react-query";
import { api } from "./client";
import type { AskAnswer } from "./types";

export function useAsk(meetingId: string) {
  return useMutation({
    mutationFn: (question: string) =>
      api<AskAnswer>(`/meetings/${encodeURIComponent(meetingId)}/ask`, { method: "POST", json: { question } }),
  });
}
