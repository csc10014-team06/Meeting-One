import { ApiError } from "@/api/client";
import { t } from "@/i18n";
import { attachError, cleanName, foldName, guestError, guestNameError } from "./guestNames";

describe("guest names (D16)", () => {
  it("trims, collapses spaces and NFC-normalises", () => {
    expect(cleanName("  Chị \t Lan  ")).toBe("Chị Lan");
    // "ị" written as i + combining dot below becomes the single precomposed letter
    expect(cleanName("Chị Lan")).toBe("Chị Lan");
    expect(foldName("CHỊ  LAN")).toBe(foldName("chị lan"));
  });

  it("accepts normal names, including N.Nhật / M.Nhật and digits", () => {
    for (const n of ["Chị Lan (đối tác)", "N.Nhật", "M.Nhật", "Team 2"]) expect(guestNameError(n)).toBeNull();
    expect(foldName("N.Nhật")).not.toBe(foldName("M.Nhật"));
  });

  it("rejects empty, too long, hidden / control characters and names without a letter or digit", () => {
    expect(guestNameError("")).toBe(t.guests.errName);
    expect(guestNameError("a".repeat(61))).toBe(t.guests.errName);
    expect(guestNameError("a".repeat(60))).toBeNull();
    expect(guestNameError("Lan​")).toBe(t.guests.errInvalid); // zero-width space
    expect(guestNameError("Lan\u0007")).toBe(t.guests.errInvalid); // bell
    expect(guestNameError("...")).toBe(t.guests.errInvalid);
    expect(guestNameError("-- !")).toBe(t.guests.errInvalid);
  });
});

describe("guest / attach errors in plain words", () => {
  it("names the clash, or says the name is invalid when the server gives no name", () => {
    expect(guestError(new ApiError(422, "invalid_request", "x", { field: "guest_names", name: "Lan" }))).toBe(t.guests.errDup("Lan"));
    expect(guestError(new ApiError(422, "invalid_request", "x", { field: "display_name" }))).toBe(t.guests.errInvalid);
    expect(guestError(new ApiError(409, "conflict", "x", { task_ids: ["t1"], speaker_ids: [] }))).toBe(t.guests.inUse(1, 0));
    expect(guestError(new Error("offline"))).toBe(t.common.networkError);
    expect(guestError(null)).toBeNull();
  });

  it("explains the project-owner rule on 403 project_id, else the error code in the user's language", () => {
    expect(attachError(new ApiError(403, "forbidden", "x", { field: "project_id" }))).toBe(t.attach.errOwner);
    expect(attachError(new ApiError(403, "forbidden", "only the host"))).toBe(t.apiErrors.forbidden);
    expect(attachError(new ApiError(422, "invalid_request", "the project is archived", { field: "project_id" }))).toBe(t.apiErrors.invalid_request);
    expect(attachError(new ApiError(418, "teapot", "server words"))).toBe("server words"); // unknown code: server text
  });
});
