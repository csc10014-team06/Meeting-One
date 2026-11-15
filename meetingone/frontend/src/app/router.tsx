import { createBrowserRouter, Navigate } from "react-router-dom";
import { LoginPage } from "@/features/auth/LoginPage";
import { SignupPage } from "@/features/auth/SignupPage";
import { Placeholder } from "@/features/Placeholder";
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
    { path: "/signup/voice", element: <Placeholder title="Mẫu giọng" /> },
    { element: <AppShell />, children: [
      { path: "/", element: <Placeholder title="Trang chủ" /> },
      { path: "/meetings/new", element: <Placeholder title="Cuộc họp mới" /> },
      { path: "/meetings/:id/processing", element: <Placeholder title="Đang xử lý" /> },
      { path: "/meetings/:id/speakers", element: <Placeholder title="Gán tên người nói" /> },
      { path: "/meetings/:id/review", element: <Placeholder title="Duyệt & xác nhận" /> },
      { path: "/meetings/:id", element: <Placeholder title="Cuộc họp" /> },
      { path: "/tasks", element: <Placeholder title="Việc của tôi" /> },
      { path: "/profile", element: <Placeholder title="Hồ sơ" /> },
      { path: "/profile/voice", element: <Placeholder title="Mẫu giọng" /> },
    ] },
  ] },
  { path: "*", element: <Navigate to="/" replace /> },
]);
