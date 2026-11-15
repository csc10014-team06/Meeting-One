import { asViewed } from "./viewAs";

test("view as participant hides host controls by treating the host as a member; real members are unchanged", () => {
  expect(asViewed({ my_role: "host" }, "participant").my_role).toBe("member");
  expect(asViewed({ my_role: "host" }, "host").my_role).toBe("host");
  expect(asViewed({ my_role: "member" }, "participant").my_role).toBe("member");
});
