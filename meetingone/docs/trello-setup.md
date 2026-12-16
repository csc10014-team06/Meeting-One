# Trello export: setup and how it works

D20 plan 2, with Trello instead of Notion. When the host confirms a meeting, its approved tasks are sent **once, one
way** to the Trello board of the meeting's project. From then on a task is changed in Trello; in the app it is
read-only and can be flagged. API: contract 0.4.0 (`docs/api-contract.md`, "v0.4"). The screens are D20 plan 3.

## How the work is divided
- **One private board per project**, created by the app the first time a meeting of the project is exported. Only the
  board's members see it, so two projects never see each other's tasks.
- The board has the columns of the old in-app board: **Cần làm / Đang làm / Xong**. Each approved task becomes a card
  in "Cần làm"; people move their cards themselves. Per week: filter the board on due dates, or use Trello's calendar
  view.
- **Board members = the project's members who linked their Trello account** in their profile. They are added when the
  board is made, when they join the project or link their account, and removed when they leave the project or unlink.
  The app only removes people it added itself: someone who was already on the board (added by hand in Trello, a
  teacher) stays, even if they also link their account. Every board is checked again at each start of the server, so
  a change made just before a stop is not lost.
- **Removals come first.** If Trello refuses to remove someone who left, the export stops with the reason and no new
  card goes to that board until a Retry works. If Trello refuses to add one person (a closed account), only that
  person is left off the board and the cards.
- **Card members = the task's assignees who are on the board.** Every assignee is also named in the card description,
  so guests, people who have not linked, and assignees outside the project still appear (as text).
- **Linking later still works.** When an assignee links their account or joins the project after the export, they are
  put on the cards of their tasks that are already in Trello. This is the only change the app makes to a card after
  the export (title, deadline and text are never touched). Each person is added to a card once: someone who takes
  themselves off a card stays off.
- A meeting in **no project is not exported** (`skipped`): attach it to a project, then Retry. Once its cards are on a
  board, the meeting **stays in that project** (moving it answers 409), so its cards are never split over two boards.
- One task has one card and one status. Two assignees share the card (D17's "own status per assignee" is not kept).

## Set up Trello (once)
1. Use a Trello **workspace private to the team**: evidence quotes are personal data (D06). Check Trello's current
   limit on members of a free workspace (7 people fit the limit known when this was written).
2. Make a **bot account** for the server (for example `meetingone.bot@…`) and add it to the workspace. Its token writes
   to Trello, so boards do not depend on one team member's account. Do not link the bot account in the app.
3. Signed in as the bot, create an **API key and a token** with read and write access, as Trello's developer guide
   ("Authorization") explains. Prefer a token that does not expire, or note when it does.
4. Find the **workspace id** (the long id, not the short name in the address): signed in as the bot, ask Trello for
   `GET /1/members/me/organizations` with the key and token and copy the `id` of the team workspace. Do this on the
   host machine: the address holds the token.
5. On the host machine, fill in `meetingone/.env` (never in Git, a chat or an issue):

| Key | Value |
|---|---|
| `TRELLO_API_KEY` | the bot's API key |
| `TRELLO_TOKEN` | the bot's token (secret) |
| `TRELLO_WORKSPACE_ID` | the workspace id from step 4 |
| `TRELLO_MODE` | `auto` (default): real when the three keys above are set, else fake; `real`; `fake` (nothing is sent); `off` |
| `TRELLO_EXPORT_EMAILS` | hosts whose meetings may be exported, comma-separated. Empty = every host |
| `APP_BASE_URL` | address used in the links back to the app. Empty = `SHARE_URL`, else `http://127.0.0.1:8000` |

Restart the server after a change. The start-up log says `Trello export: REAL` or `FAKE`.

- One token serves the whole server. If people outside the team can sign up, fill in `TRELLO_EXPORT_EMAILS`.
- Use real mode **only on the shared host**. Boards are found by `<server id>/<project id>`, where the server id is a
  random id made by the database migration, so a laptop that borrows the token does not write to the host's boards;
  it still makes boards of its own in the team's workspace.
- The fake client stores no board and tracks no member, so running fake for a while never changes the real boards.
- A quick tunnel gets a new address on every start, so links already in Trello stop working. Use the named tunnel (D18).

## Each member: link your Trello account
In the profile, enter your Trello username (`@name` or `name`). The server checks it with Trello and stores the
account's id; one MeetingOne account per Trello account. Until you link, you are named on your cards but are not a
card or board member. An empty value unlinks. Until the profile screen has the field (plan 3), the API is
`PATCH /api/v1/me` with `{"trello_username": "name"}`.

An account linked while the server used the **fake** client has a fake id: after the switch to real keys, link it
again.

## What happens on confirm
1. `POST /meetings/{id}/confirm` stores a `trello_exports` row (`pending`, or `skipped` with the reason) in the same
   transaction; the job is queued once that transaction commits. The confirm answers at once and never depends on
   Trello. Only the confirm starts an export: a script that sets `review_state` itself sends nothing.
2. A background thread of its own opens the project's board (found by the `MeetingOne project: <server id>/<project
   id>` line in its description, else created private in the workspace with the three lists), updates its members,
   then sends the tasks one by one and saves each card id before the next task. Card members are the assignees who
   are on the board after that update.
3. The final state is stored:

| State | Meaning |
|---|---|
| `pending` | queued or running; continues after a server restart |
| `done` | every approved task has a card |
| `partial` / `failed` | some / no tasks were sent; the reason is in the `error` columns |
| `fake` | the fake client ran, nothing was sent (D07) |
| `skipped` | the meeting is in no project, or the host is not in `TRELLO_EXPORT_EMAILS` (the `error` says which) |

### What a card holds
| Field | Value |
|---|---|
| Name | task title |
| Members | assignees on the board |
| Due | deadline in the meeting's time zone, stored by Trello in UTC; empty when unknown (rule 6) |
| Description | assignees, deadline and the words said, meeting title and date, each quote (`> seg_0012: "..."`), a link back to the task, and last the line `MeetingOne ID: {meeting_id}/{task_id}` |

**Do not edit or delete the `MeetingOne ID` line of a card, or the `MeetingOne project` line of a board**: they prevent
duplicates. Archived cards still count (they are never created again). Do not close a project board: the export stops
and asks to reopen it.

**No duplicates:** a task with a card is never sent again, and before creating anything the app asks Trello which cards
the board already has. Remaining risk: Trello created a card but its answer was lost, and a retry comes before the card
shows up in the board's card list.

## A task that keeps failing
The host sees the reason on the task (`export_error`) and on the meeting.
- Most errors are about the setup: a wrong key or token, a bot that is not in the workspace, a closed board. Fix it in
  Trello or `.env`, then Retry. Only the missing tasks are sent.
- If Trello refuses the content of one task, create its card by hand on the board. The app then still shows that task
  as "not in Trello" (it cannot be flagged); everything else works.

## Retry, or export an older meeting
The host retries from the app (`POST /meetings/{id}/export/trello/retry`, for `partial` / `failed`, `fake` once the
keys are set, or `skipped` once the meeting is in a project and its host may export). On the host machine, in
`meetingone/` with the venv active:
```
python -m backend.services.export_trello <meeting_id>
```
It sends only what is missing. It also exports meetings confirmed before this feature, meetings exported with the fake
client, and meetings skipped because of `TRELLO_EXPORT_EMAILS`: whoever runs it on the host decides that. The meeting
id is in the app's address bar.

**One run at a time.** Retry and the command line first set the export to `pending` with a single conditional UPDATE;
if another run already holds it, they refuse ("queued or running"), so the same cards are never created twice. Do not
restart the server while the command runs: at start-up the server takes over every `pending` export. If the command
crashes, it marks the export `failed`.

**Deleting a meeting** is allowed while its export is `pending`. The job stops at the next task, so at most one more
card can appear in Trello; cards already in Trello are kept (one way). Blocking the delete instead could lock a meeting
for good when the export never runs (for example `TRELLO_MODE` switched to `off`).

## Open: a linked account is not proven to be the person's
The server checks that the Trello username exists and is not linked to another MeetingOne account, but not that it
belongs to the person who enters it. So a member could link someone else's username: that Trello account would then
be put on the member's project boards (and the real owner could not link it until it is unlinked). With sign-up closed
to the 7 team accounts (D18) the risk is small. Options, to decide: a "Connect Trello" button that asks Trello for the
person's own token (proves the account), or the project owner confirms each link. Until then, the host can check a
board's members in Trello.

## Not checked against Trello's documentation
The developer site could not be reached while this was written; the calls follow the widely used `py-trello` client.
Check these during the first real run (test checklist 63-70):
- the rate limit (the client waits about 0.1 s between calls and backs off on 429);
- the 16384-character limit of card names and descriptions (long quotes are cut, the ID line is kept);
- whether `GET /boards/{id}/cards/all` returns every card of a large board in one answer.

## Differences from the D20 plan 2 text
- **Trello instead of Notion**: one private board per project instead of one team database, linked accounts so tasks
  have real members. Decided by Long after the review of PR #21 (projects must not see each other's tasks).
- Export data lives in tables of its own (`trello_exports`, `trello_cards`, `trello_boards`, `trello_board_members`,
  migration `0009`), not in new columns of `tasks` and `meetings`. Migration `0010` lets a flag be `resolved`.
- The export runs on a single-thread pool of its own, not on the JobRunner's pool: a slow Trello (up to 60 s waits on
  429) never holds up a transcription, and a long recording never delays an export. Board-member updates run on it too.
- `Meeting.export_error` and the retry of a `fake` export are additions; `trello_url` is null for fake cards.
- `TRELLO_EXPORT_EMAILS`, `TRELLO_MODE=off` and the `skipped` state are additions.
- One exception to "never changes a task after the export": people who link their Trello account (or join the project)
  later are added as members of their existing cards. Decided by Long.
- The client uses `requests`, which the project already depends on, instead of `httpx`.

## Flags after the export
A member who sees a problem with their task flags it in the app ("Việc của tôi"); only tasks in Trello can be flagged.
The host (or project owner) fixes the card in Trello, then resolves the flag with an optional reply. The app never
changes the task.

## Not in this part
The screens (D20 plan 3): the Trello field in the profile, "Đang chuyển sang Trello…", "Mở trong Trello", the "Xuất thử"
label, the Retry button and its "skipped" reasons, the new resolve form. "Upcoming planned meetings" on the project page
waits for plan 1.
