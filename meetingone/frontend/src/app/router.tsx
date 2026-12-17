import { createBrowserRouter, Navigate } from "react-router-dom";
import { LoginPage } from "@/features/auth/LoginPage";
import { SignupPage } from "@/features/auth/SignupPage";
import { VoiceSamplePage } from "@/features/auth/VoiceSamplePage";
import { HomePage } from "@/features/meetings/HomePage";
import { MeetingPage } from "@/features/meetings/MeetingPage";
import { PrintPage } from "@/features/meetings/PrintPage";
import { ProfilePage } from "@/features/profile/ProfilePage";
import { ReviewPage } from "@/features/review/ReviewPage";
import { MyTasksPage } from "@/features/tasks/MyTasksPage";
import { FlagsPage } from "@/features/tasks/FlagsPage";
import { ProjectsPage } from "@/features/projects/ProjectsPage";
import { ProjectPage } from "@/features/projects/ProjectPage";
import { SearchPage } from "@/features/search/SearchPage";
import { NewMeetingPage } from "@/features/meetings/NewMeetingPage";
import { ProcessingPage } from "@/features/meetings/ProcessingPage";
import { SpeakersPage } from "@/features/meetings/SpeakersPage";
import { MeetingsPage } from "@/features/meetings/MeetingsPage";
import { HelpPage } from "@/features/meetings/HelpPage";
import { PlansPage } from "@/features/plans/PlansPage";
import { PlanPage } from "@/features/plans/PlanPage";
import { PlanFormPage } from "@/features/plans/PlanFormPage";
import { SidebarProjects } from "@/features/meetings/common";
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
    // the print view of the minutes (Export -> Print / Save PDF): no sidebar or player, only the document
    { path: "/meetings/:id/print", element: <PrintPage /> },
    { element: <AppShell sidebarExtra={<SidebarProjects />} player={<PlayerBar />} />, children: [
      { path: "/", element: <HomePage /> },
      { path: "/meetings", element: <MeetingsPage /> },
      { path: "/meetings/new", element: <NewMeetingPage /> },
      { path: "/meetings/:id/processing", element: <ProcessingPage /> },
      { path: "/meetings/:id/speakers", element: <SpeakersPage /> },
      { path: "/meetings/:id/review", element: <ReviewPage /> },
      { path: "/meetings/:id", element: <MeetingPage /> },
      { path: "/plans", element: <PlansPage /> },
      { path: "/plans/new", element: <PlanFormPage key="new" /> },
      { path: "/plans/:id", element: <PlanPage /> },
      { path: "/plans/:id/edit", element: <PlanFormPage key="edit" /> },
      { path: "/projects", element: <ProjectsPage /> },
      { path: "/projects/:id", element: <ProjectPage /> },
      { path: "/tasks", element: <MyTasksPage /> },
      { path: "/my-tasks", element: <Navigate to="/tasks" replace /> },
      { path: "/flags", element: <FlagsPage /> },
      { path: "/search", element: <SearchPage /> },
      { path: "/help", element: <HelpPage /> },
      { path: "/profile", element: <ProfilePage /> },
      { path: "/profile/voice", element: <VoiceSamplePage /> },
    ] },
  ] },
  { path: "*", element: <Navigate to="/" replace /> },
]);
