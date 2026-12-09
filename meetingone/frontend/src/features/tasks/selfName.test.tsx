import { render, screen } from "@testing-library/react";
import type { TaskAssignee, User } from "@/api/types";
import { UserProvider } from "@/app/AuthProvider";
import { AssigneeList } from "@/features/tasks/AssigneeStatus";
import { t } from "@/i18n";

const me = { user_id: 4, display_name: "M.Nhật", full_name: "Đặng Minh Nhật", email: "m@x.vn", nicknames: [],
  has_voice_sample: false, avatar_url: null } as User;
const row = (user_id: number | null, display_name: string): TaskAssignee => ({ speaker_id: null, display_name, user_id,
  guest_id: null, work_status: "todo", progress_note: null, avatar_url: null });

test("my own name shows as the pronoun, other people keep their names", () => {
  render(<UserProvider value={me}><AssigneeList rows={[row(4, "M.Nhật"), row(2, "Long")]} /></UserProvider>);
  expect(screen.getByText(t.common.you)).toBeInTheDocument();
  expect(screen.getByText("Long")).toBeInTheDocument();
  expect(screen.queryByText("M.Nhật")).toBeNull();
});

test("without a signed-in user (tests, stories) the real names stay", () => {
  render(<AssigneeList rows={[row(4, "M.Nhật")]} />);
  expect(screen.getByText("M.Nhật")).toBeInTheDocument();
});
