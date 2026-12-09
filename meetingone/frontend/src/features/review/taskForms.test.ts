import { addSchema, editSchema, parsePerson, personOptions, personValue } from "./TaskDialogs";
import { newMeetingSchema } from "@/features/meetings/NewMeetingPage";

describe("task form schemas", () => {
  const edit = { title: "Gửi bảng đối chiếu", deadline: "2026-11-20T23:59", deadline_text: "thứ sáu", assignees: [{ value: "u:3", name: "N.Nhật" }] };

  it("accepts a valid edit and an empty deadline", () => {
    expect(editSchema.safeParse(edit).success).toBe(true);
    expect(editSchema.safeParse({ ...edit, deadline: "" }).success).toBe(true);
  });

  it("refuses an empty title and a deadline without a time (D10)", () => {
    expect(editSchema.safeParse({ ...edit, title: "   " }).success).toBe(false);
    expect(editSchema.safeParse({ ...edit, deadline: "2026-11-20" }).success).toBe(false);
  });

  it("needs one to five evidence lines for a manual task (rule 5)", () => {
    const base = { title: "Việc AI bỏ sót", deadline: "", assignees: [] };
    expect(addSchema.safeParse({ ...base, evidence: [] }).success).toBe(false);
    expect(addSchema.safeParse({ ...base, evidence: ["seg_0001"] }).success).toBe(true);
    expect(addSchema.safeParse({ ...base, evidence: ["a", "b", "c", "d", "e", "f"] }).success).toBe(false);
  });
});

describe("assignee / speaker picker values (participants and guests, D16)", () => {
  const m = {
    participants: [{ user_id: 3, display_name: "N.Nhật", full_name: "Nguyễn Phạm Minh Nhật", has_voice_sample: false, role: "member" as const }],
    guests: [{ guest_id: 7, display_name: "Chị Lan" }],
  };

  it("lists participants as u:<id> and guests as g:<id>", () => {
    expect(personOptions(m).map((o) => o.value)).toEqual(["u:3", "g:7"]);
    expect(personOptions(m)[1].text).toBe("Chị Lan");
  });

  it("round-trips every option through parsePerson / personValue", () => {
    for (const o of personOptions(m)) expect(personValue(parsePerson(o.value)!)).toBe(o.value);
    expect(parsePerson("u:3")).toEqual({ user_id: 3 });
    expect(parsePerson("g:7")).toEqual({ guest_id: 7 });
  });

  it("treats nobody and junk as null, and an assignee with neither id as empty", () => {
    expect(parsePerson("")).toBeNull();
    expect(parsePerson("3")).toBeNull();
    expect(parsePerson("x:3")).toBeNull();
    expect(parsePerson("g:")).toBeNull();
    expect(personValue({ user_id: null, guest_id: null })).toBe("");
    expect(personValue({ user_id: null, guest_id: 7 })).toBe("g:7");
  });
});

describe("new meeting schema", () => {
  const base = { project: "", title: "Họp tuần 3", meeting_date: "2026-11-16", people: [], consent: true };
  const file = (name: string, size = 10) => new File([new Uint8Array(size)], name);

  it("needs a supported audio file", () => {
    expect(newMeetingSchema.safeParse({ ...base, file: null }).success).toBe(false);
    expect(newMeetingSchema.safeParse({ ...base, file: file("notes.txt") }).success).toBe(false);
    expect(newMeetingSchema.safeParse({ ...base, file: file("hop.m4a") }).success).toBe(true);
  });

  it("needs everyone's consent to the recording (v2)", () => {
    expect(newMeetingSchema.safeParse({ ...base, consent: false, file: file("hop.wav") }).success).toBe(false);
  });

  it("needs a meeting date", () => {
    expect(newMeetingSchema.safeParse({ ...base, meeting_date: "", file: file("hop.wav") }).success).toBe(false);
  });
});
