// Definition of done, through the real UI: sign up + record a voice sample (fake microphone), a second person with a
// sample, upload a meeting, speakers arrive pre-named, host reviews and confirms, each person sees their tasks and a
// click on evidence plays the audio (audio.currentTime moves).
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const PASSWORD = "matkhau-123";

function wav(seconds: number, freq: number): Buffer {
  const rate = 16000, n = seconds * rate, buf = Buffer.alloc(44 + n * 2);
  buf.write("RIFF", 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write("WAVE", 8); buf.write("fmt ", 12);
  buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(rate, 24);
  buf.writeUInt32LE(rate * 2, 28); buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write("data", 36); buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) buf.writeInt16LE(Math.round(Math.sin((2 * Math.PI * freq * i) / rate) * 6000), 44 + i * 2);
  return buf;
}

async function memberWithVoice(request: APIRequestContext, base: string) {
  const headers = { Origin: base };
  const r = await request.post("/api/v1/auth/signup", { headers, data: { email: "vy@e2e.test", password: PASSWORD, full_name: "Thái Vy", display_name: "Vy", nicknames: ["Vy Thái"] } });
  expect(r.status()).toBe(201);
  const v = await request.post("/api/v1/me/voice-sample", { headers, multipart: { consent: "true", file: { name: "voice.wav", mimeType: "audio/wav", buffer: wav(22, 330) } } });
  expect(v.status()).toBe(201);
}

async function playFirstEvidence(page: Page) {
  await page.locator("[data-testid=kcard] .ev-chip").first().click();
  await expect.poll(() => page.evaluate(() => (document.querySelector("[data-testid=player-audio]") as HTMLAudioElement).currentTime)).toBeGreaterThan(0);
  expect(await page.evaluate(() => (document.querySelector("[data-testid=player-audio]") as HTMLAudioElement).src)).toContain("/audio");
}

test("upload → name speakers → review → confirm → task manager with evidence playback and a flag", async ({ page, browser, request, baseURL }) => {
  await memberWithVoice(request, baseURL!);

  // host signs up in the UI and records a voice sample with the (fake) microphone
  await page.goto("/signup");
  await page.getByLabel("Họ và tên").fill("Trần Hoàng Long");
  await page.getByLabel("Tên hiển thị").fill("Long");
  await page.getByLabel("Email").fill("long@e2e.test");
  await page.getByLabel("Mật khẩu").fill(PASSWORD);
  await page.getByRole("button", { name: /ghi mẫu giọng/ }).click();
  await expect(page).toHaveURL(/\/signup\/voice$/);
  await page.getByRole("button", { name: "Bắt đầu ghi" }).click();
  await expect(page.getByText(/Đang ghi/)).toBeVisible();
  await page.waitForTimeout(21_500);
  await page.getByRole("button", { name: "Dừng" }).click();
  await expect(page.getByText(/Mẫu giọng đạt/)).toBeVisible();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Lưu mẫu giọng" }).click();
  await expect(page).toHaveURL(/\/$/);

  // new meeting with Vy, a 30 s recording
  await page.goto("/meetings/new");
  await page.getByLabel("Tên cuộc họp").fill("Kịch bản 3 (e2e)");
  await page.getByLabel(/Tìm theo tên/).fill("vy");
  await page.getByRole("button", { name: /vy@e2e\.test/ }).click();
  await page.locator("input[type=file]").setInputFiles({ name: "kichban3.wav", mimeType: "audio/wav", buffer: wav(30, 200) });
  await page.getByRole("checkbox", { name: /đồng ý cho ghi âm/ }).check(); // v2: recording consent
  await page.getByRole("button", { name: "Tạo & bắt đầu xử lý" }).click();
  await expect(page).toHaveURL(/\/processing$/);

  // checkpoint 1: speakers pre-named from the two voice samples
  await page.getByRole("link", { name: /Gán tên người nói/ }).click();
  // the pickers are Radix Selects: the chosen user_id is on the trigger's data-value
  await expect(page.getByRole("combobox", { name: "Tên của Người nói 1" })).toHaveAttribute("data-value", /\d+/);
  await expect(page.getByRole("combobox", { name: "Tên của Người nói 2" })).toHaveAttribute("data-value", /\d+/);
  await page.getByRole("button", { name: /Xác nhận và tạo danh sách việc/ }).click();
  await expect(page).toHaveURL(/\/meetings\/mtg_[a-z0-9]+(\?.*)?$/, { timeout: 30_000 });

  // checkpoint 2 (v2, D13): give every kept task an owner, then one confirm approves them
  await page.getByRole("link", { name: "Duyệt & xác nhận" }).click();
  const rows = page.locator(".rv-row");
  await expect(rows.first()).toBeVisible();
  const n = await rows.count();
  for (let i = 0; i < n; i++) {
    const row = rows.nth(i);
    const select = row.getByRole("combobox");
    if ((await select.getAttribute("data-value")) === "") {
      await select.click();
      await page.getByRole("option", { name: "Vy", exact: true }).click();
    }
    await expect(select).not.toHaveAttribute("data-value", "");
    await expect(row.locator(".sel.warn")).toHaveCount(0);
  }
  await page.locator(".confirm-bar").getByRole("button", { name: /Xác nhận & giao/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: /Xác nhận & giao/ }).click();
  await expect(page.locator(".m-meta").getByText("Đã xác nhận", { exact: true })).toBeVisible();

  // each person sees their tasks and hears the evidence
  await page.goto("/tasks");
  await expect(page.locator("[data-testid=kcard]").first()).toBeVisible();
  await playFirstEvidence(page);

  const vy = await browser.newContext({ baseURL });
  const vyPage = await vy.newPage();
  await vyPage.goto("/login");
  await vyPage.getByLabel("Email").fill("vy@e2e.test");
  await vyPage.getByLabel("Mật khẩu").fill(PASSWORD);
  await vyPage.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(vyPage).toHaveURL(/\/$/); // signed in (cookie set) before leaving the page
  await vyPage.goto("/tasks");
  await expect(vyPage.locator("[data-testid=kcard]").first()).toBeVisible();
  await playFirstEvidence(vyPage);

  // task manager (D15): Vy flags a task for the host; it moves to the "Gắn cờ" column
  await vyPage.locator("[data-testid=kcard]").first().getByRole("button", { name: /Gắn cờ/ }).click();
  await vyPage.getByRole("radio", { name: "Không phải việc của tôi" }).click();
  await vyPage.getByRole("button", { name: "Gửi cờ cho chủ trì" }).click();
  await expect(vyPage.getByRole("region", { name: "Gắn cờ" }).locator("[data-testid=kcard]")).toHaveCount(1);
  await vy.close();

  // the host sees it on "Cờ cần xử lý" and keeps the task as is
  await page.goto("/flags");
  await expect(page.locator("[data-testid=flag-card]")).toHaveCount(1);
  await page.getByRole("button", { name: "Giữ nguyên" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Giữ việc" }).click();
  await expect(page.locator("[data-testid=flag-card]")).toHaveCount(0);
});
