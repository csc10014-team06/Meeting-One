import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ApiError } from "@/api/client";
import { AuthTabs } from "@/features/auth/AuthLayout";
import { uploadErrorText } from "./uploadErrors";

const quota = (q: string, extra: Record<string, unknown> = {}) =>
  new ApiError(429, "quota_exceeded", "raw english", { quota: q, limit: 3, used: 3, retry_after_s: 7200, ...extra });

test("shared-server upload errors are shown in Vietnamese", () => {
  expect(uploadErrorText(quota("meetings_per_day"))).toBe(
    "Bạn đã tạo 3 cuộc họp trong 24 giờ qua (tối đa 3). Thử lại sau 2 giờ.");
  expect(uploadErrorText(quota("audio_min_per_day", { limit: 60 }))).toContain("60 phút ghi âm");
  expect(uploadErrorText(quota("server_audio_min_per_day", { retry_after_s: 30 }))).toContain("Thử lại sau ít phút");
  expect(uploadErrorText(quota("storage_mb", { limit: 1024 }))).toContain("1024 MB");
  expect(uploadErrorText(new ApiError(413, "audio_too_long", "x", { max_audio_min: 90 }))).toContain("90 phút");
  expect(uploadErrorText(new ApiError(507, "server_storage_full", "x"))).toContain("hết dung lượng");
  expect(uploadErrorText(new ApiError(413, "file_too_large", "x"))).toBe("File lớn hơn 200 MB.");
  expect(uploadErrorText(new ApiError(422, "invalid_request", "something else"))).toBe("something else");
});

test("the sign-up tab disappears when the host closed sign-up", () => {
  const { rerender } = render(<MemoryRouter><AuthTabs mode="signin" /></MemoryRouter>);
  expect(screen.getByRole("link", { name: "Đăng ký" })).toBeInTheDocument();
  rerender(<MemoryRouter><AuthTabs mode="signin" signupOpen={false} /></MemoryRouter>);
  expect(screen.queryByRole("link", { name: "Đăng ký" })).toBeNull();
});
