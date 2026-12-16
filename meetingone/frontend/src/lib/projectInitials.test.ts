import { describe, expect, it } from "vitest";
import { projectInitials } from "./projectInitials";

describe("projectInitials", () => {
  it("skips separators such as the middle dot", () => {
    expect(projectInitials("CS252 · MeetingOne")).toBe("CS");
  });
  it("uses the first letters of the first two words", () => {
    expect(projectInitials("Computer Vision")).toBe("CV");
    expect(projectInitials("App Quản lý Thư viện")).toBe("AQ");
    expect(projectInitials("Đồ án Kiến trúc")).toBe("ĐÁ");
  });
  it("keeps a leading acronym", () => {
    expect(projectInitials("CLB Tiếng Anh K22")).toBe("CL");
  });
  it("handles one word and empty names", () => {
    expect(projectInitials("Analytics")).toBe("AN");
    expect(projectInitials(" · ")).toBe("?");
  });
});
