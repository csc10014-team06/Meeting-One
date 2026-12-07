import { createBrowserRouter, Navigate } from "react-router-dom";
import { LoginPage } from "@/features/auth/LoginPage";
import { SignupPage } from "@/features/auth/SignupPage";
import { VoiceSamplePage } from "@/features/auth/VoiceSamplePage";
import { HomePage } from "@/features/meetings/HomePage";
import { MeetingPage } from "@/features/meetings/MeetingPage";
import { ProfilePage } from "@/features/profile/ProfilePage";
import { ReviewPage } from "@/features/review/ReviewPage";
import { MyTasksPage } from "@/features/tasks/MyTasksPage";
import { SearchPage } from "@/features/search/SearchPage";
import { NewMeetingPage } from "@/features/meetings/NewMeetingPage";
import { ProcessingPage } from "@/features/meetings/ProcessingPage";
import { SpeakersPage } from "@/features/meetings/SpeakersPage";
import { RecentMeetings } from "@/features/meetings/common";
import { PlayerBar } from "@/player/PlayerBar";
import { AppShell } from "./AppShell";
import { PublicOnly, RequireAuth } from "./AuthProvider";

// Figma screens -> routes (technical plan, "Screens to routes")
export const router = createBrowserRouter([
  { element: <PublicOnly />, children: [
    { path: "/login", element: <LoginPage /> },
  ] },
  // not under PublicOnly: right after sign-up the user is signed in and must still reach /signup/voice
  { path: "/signup", element: <SignupPage /> },
  { element: <RequireAuth />, children: [
    { path: "/signup/voice", element: <VoiceSamplePage fromSignup /> },
    { element: <AppShell sidebarExtra={<RecentMeetings />} player={<PlayerBar />} />, children: [
      { path: "/", element: <HomePage /> },
      { path: "/meetings/new", element: <NewMeetingPage /> },
      { path: "/meetings/:id/processing", element: <ProcessingPage /> },
      { path: "/meetings/:id/speakers", element: <SpeakersPage /> },
      { path: "/meetings/:id/review", element: <ReviewPage /> },
      { path: "/meetings/:id", element: <MeetingPage /> },
      { path: "/tasks", element: <MyTasksPage /> },
      { path: "/search", element: <SearchPage /> },
      { path: "/profile", element: <ProfilePage /> },
      { path: "/profile/voice", element: <VoiceSamplePage /> },
    ] },
  ] },
  { path: "*", element: <Navigate to="/" replace /> },
]);
