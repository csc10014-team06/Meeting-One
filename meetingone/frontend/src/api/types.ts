// Types generated from docs/openapi.yaml (npm run gen:api). A renamed field breaks the build, not the demo.
import type { components } from "./schema";

type S = components["schemas"];

export type User = S["User"];
export type UserBrief = S["UserBrief"];
export type Participant = S["Participant"];
export type VoiceSample = S["VoiceSample"];
export type Meeting = S["Meeting"];
export type MeetingStatus = S["MeetingStatus"];
export type MeetingStatusInfo = S["MeetingStatusInfo"];
export type ReviewState = S["ReviewState"];
export type Speaker = S["Speaker"];
export type Guest = S["Guest"];
export type Task = S["Task"];
export type TaskAssignee = S["TaskAssignee"];
export type AssigneeRef = S["AssigneeRef"];
export type MyTask = S["MyTask"];
export type Evidence = S["Evidence"];
export type TasksDocument = S["TasksDocument"];
export type TaskReviewStatus = S["TaskReviewStatus"];
export type ErrorBody = S["ErrorBody"];
export type FlagReason = S["FlagReason"];
export type Flag = S["Flag"];
export type FlagItem = S["FlagItem"];
export type Project = S["Project"];
export type MeetingPlan = S["MeetingPlan"];
export type MeetingPlanCreate = S["MeetingPlanCreate"];
export type MeetingPlanUpdate = S["MeetingPlanUpdate"];
export type ProjectBrief = S["ProjectBrief"];
export type ProjectOverview = S["ProjectOverview"];
export type MemberLoad = S["MemberLoad"];
export type Notification = S["Notification"];
export type NotificationList = S["NotificationList"];
export type Page<T> = { items: T[]; total: number; limit: number; offset: number };
// v0.3 contract: Search (GET /search) and Ask (POST /meetings/{id}/ask)
export type SnippetPart = S["SnippetPart"];
export type SearchHit = S["SearchHit"];
export type SearchPage = S["SearchPage"];
export type AskRequest = S["AskRequest"];
export type AskAnswer = S["AskAnswer"];
export type Citation = S["Citation"];

// transcript.schema.json (format 1.0.0), bundled into the generated file
export type Transcript = S["transcript.schema"];
export type Segment = Transcript["segments"][number];
export type TranscriptSpeaker = Transcript["speakers"][number];
