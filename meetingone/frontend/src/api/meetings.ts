import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { asViewed, useViewAs } from "@/app/viewAs";
import { api, uploadWithProgress, url } from "./client";
import type { Meeting, MeetingStatusInfo, Page, Speaker, Transcript, VoiceSample } from "./types";

export const PROCESSING = ["queued", "diarizing", "transcribing", "summarizing"];
export const keys = {
  meetings: ["meetings"] as const,
  meeting: (id: string) => ["meeting", id] as const,
  status: (id: string) => ["meeting", id, "status"] as const,
  transcript: (id: string) => ["meeting", id, "transcript"] as const,
  speakers: (id: string) => ["meeting", id, "speakers"] as const,
  tasks: (id: string) => ["meeting", id, "tasks"] as const,
  summary: (id: string) => ["meeting", id, "summary"] as const,
  voice: ["voice-sample"] as const,
};

export const audioUrl = (meetingId: string) => url(`/meetings/${encodeURIComponent(meetingId)}/audio`);

/** One page of GET /meetings (offset paging) for the all-meetings page. */
export function useMeetingsPage(offset: number, limit = 20) {
  const view = useViewAs();
  return useQuery({
    queryKey: [...keys.meetings, "page", offset, limit],
    queryFn: () => api<Page<Meeting>>("/meetings", { query: { limit, offset } }),
    select: (d) => ({ ...d, items: d.items.map((m) => asViewed(m, view)) }),
    placeholderData: (prev) => prev,
  });
}

export function useMeetings(limit = 50) {
  const view = useViewAs();
  return useQuery({
    queryKey: [...keys.meetings, limit],
    queryFn: () => api<Page<Meeting>>("/meetings", { query: { limit } }),
    select: (d) => ({ ...d, items: d.items.map((m) => asViewed(m, view)) }),
    // keep the list fresh while something is processing
    refetchInterval: (q) => (q.state.data?.items.some((m) => PROCESSING.includes(m.status)) ? 4000 : false),
  });
}

export function useMeeting(id: string) {
  const view = useViewAs();
  return useQuery({ queryKey: keys.meeting(id), queryFn: () => api<Meeting>(`/meetings/${id}`), select: (m) => asViewed(m, view) });
}

/** Polls every 2.5 s while the meeting is processing (technical plan: refetchInterval 2500). */
export function useMeetingStatus(id: string) {
  return useQuery({
    queryKey: keys.status(id),
    queryFn: () => api<MeetingStatusInfo>(`/meetings/${id}/status`),
    refetchInterval: (q) => (!q.state.data || PROCESSING.includes(q.state.data.status) ? 2500 : false),
  });
}

export function useTranscript(id: string, enabled = true) {
  return useQuery({ queryKey: keys.transcript(id), queryFn: () => api<Transcript>(`/meetings/${id}/transcript`), enabled });
}

export function useSpeakers(id: string, enabled = true) {
  return useQuery({
    queryKey: keys.speakers(id),
    queryFn: () => api<{ speakers: Speaker[] }>(`/meetings/${id}/speakers`).then((r) => r.speakers),
    enabled,
  });
}

function useInvalidateMeeting(id: string) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["meeting", id] });
    qc.invalidateQueries({ queryKey: keys.meetings });
  };
}

export function useNameSpeaker(id: string) {
  const qc = useQueryClient();
  const inv = useInvalidateMeeting(id);
  return useMutation({
    mutationFn: ({ speakerId, body }: { speakerId: string; body: { user_id: number } | { guest_id: number } | { display_name: string | null } }) =>
      api<Speaker>(`/meetings/${id}/speakers/${speakerId}`, { method: "PUT", json: body }),
    onSuccess: (sp) => {
      qc.setQueryData<Speaker[]>(keys.speakers(id), (old) => old?.map((x) => (x.speaker_id === sp.speaker_id ? sp : x)));
      qc.invalidateQueries({ queryKey: keys.transcript(id) });
      qc.invalidateQueries({ queryKey: keys.tasks(id) });
    },
    onError: inv,
  });
}

export function useConfirmSpeakers(id: string) {
  const inv = useInvalidateMeeting(id);
  return useMutation({ mutationFn: () => api<Meeting>(`/meetings/${id}/speakers/confirm`, { method: "POST" }), onSettled: inv });
}

/** Match the voices again with the participants' current voice samples (no paid API call; up to a minute). */
export function useRematchSpeakers(id: string) {
  const qc = useQueryClient();
  const inv = useInvalidateMeeting(id);
  return useMutation({
    mutationFn: () => api<{ speakers: Speaker[]; matched: number; without_sample: string[] }>(`/meetings/${id}/speakers/rematch`, { method: "POST" }),
    onSuccess: (r) => {
      qc.setQueryData(keys.speakers(id), r.speakers);
      inv();
    },
  });
}

export function useRetry(id: string) {
  const inv = useInvalidateMeeting(id);
  return useMutation({ mutationFn: () => api<Meeting>(`/meetings/${id}/retry`, { method: "POST" }), onSettled: inv });
}

export function useDeleteMeeting(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>(`/meetings/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      qc.removeQueries({ queryKey: ["meeting", id] });
      qc.invalidateQueries({ queryKey: keys.meetings });
    },
  });
}

/** Host edits the text of one segment (before confirm). 409 + details.task_ids when an evidence quote would break. */
export function useUpdateSegment(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ segmentId, text }: { segmentId: string; text: string }) =>
      api<Transcript["segments"][number]>(`/meetings/${id}/segments/${segmentId}`, { method: "PATCH", json: { text } }),
    onSuccess: (seg) => {
      qc.setQueryData<Transcript>(keys.transcript(id), (tr) =>
        tr ? { ...tr, segments: tr.segments.map((g) => (g.segment_id === seg.segment_id ? { ...g, text: seg.text } : g)) } : tr);
      qc.invalidateQueries({ queryKey: keys.tasks(id) });
    },
  });
}

/** Host adds a guest (a name only: no account, no access, D16) before confirm. 422 when the name clashes. */
export function useAddGuest(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (display_name: string) => api<Meeting>(`/meetings/${id}/guests`, { json: { display_name } }),
    onSuccess: (m) => {
      qc.setQueryData(keys.meeting(id), m);
      qc.invalidateQueries({ queryKey: keys.meetings });
    },
  });
}

/** 409 + details.task_ids / speaker_ids while a task or a speaker still points to the guest. */
export function useRemoveGuest(id: string) {
  const inv = useInvalidateMeeting(id);
  return useMutation({
    mutationFn: (guestId: number) => api<void>(`/meetings/${id}/guests/${guestId}`, { method: "DELETE" }),
    onSuccess: inv,
  });
}

/** Host attaches the meeting to a project they are a member of, or detaches it with null (also after confirm). */
export function useSetMeetingProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (projectId: number | null) => api<Meeting>(`/meetings/${id}/project`, { method: "PUT", json: { project_id: projectId } }),
    onSuccess: (m) => {
      qc.setQueryData(keys.meeting(id), m);
      for (const k of [keys.meetings, ["projects"], ["project"], ["my-tasks"]]) qc.invalidateQueries({ queryKey: k });
    },
  });
}

export function uploadMeeting(form: FormData, onProgress: (f: number) => void) {
  return uploadWithProgress<Meeting>("/meetings", form, onProgress);
}

// ---- voice sample ----
/** `enabled`: pass the user's has_voice_sample, so a user without one does not fetch a 404. */
export function useVoiceSample(enabled = true) {
  return useQuery({
    queryKey: keys.voice,
    enabled,
    queryFn: () => api<VoiceSample>("/me/voice-sample").catch((e) => (e.status === 404 ? null : Promise.reject(e))),
  });
}

export const voiceAudioUrl = () => url("/me/voice-sample/audio");

export function useUploadVoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (blob: Blob) => {
      const f = new FormData();
      const ext = blob.type.includes("mp4") ? "mp4" : blob.type.includes("ogg") ? "ogg" : blob.type.includes("wav") ? "wav" : "webm";
      f.append("file", blob, `voice.${ext}`);
      f.append("consent", "true");
      return api<VoiceSample>("/me/voice-sample", { form: f });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: keys.voice });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function useDeleteVoice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>("/me/voice-sample", { method: "DELETE" }),
    onSuccess: () => {
      qc.setQueryData(keys.voice, null);
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

/** Which AI the backend runs: "real" (DeepInfra + Gemini) or "fake" (replays data/samples). */
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => api<{ ok: boolean; pipeline: string; pipeline_reason?: string; signup_open?: boolean;
      private_directory?: boolean }>("/health"),
    staleTime: 60_000,
  });
}

/** Shared-server switches (D18). Unknown while /health loads: sign-up shown, directory treated as open. */
export function useServerFlags() {
  const h = useHealth().data;
  return { signupOpen: h?.signup_open !== false, privateDirectory: h?.private_directory === true };
}
