# Swim — calendar

Status: the first steps are built (see Order): one-off events for the owner or an agent, alerts, and a
task's due date. The rest is thinking, not decided until the owner says so.

Everything timed that the owner or an agent sets: events, reminders, things that repeat, and the
owner's outside calendars. Read `VISION.md` first. What Swim itself runs on a schedule (Dream,
nightly reconciliations) is not here: those are routines, in `docs/ROUTINES.md`.
Both run on the same clock, the heartbeat, described there.

## Calendar or routine

- **Calendar**: made by the owner or by an agent, for someone. "Remind me Thursday if the client
  hasn't answered", "every Monday, send me the sales", "recheck the build every 10 minutes until it is green".
- **Routine**: shipped by Swim, a system automation. The owner turns it on or off and adjusts it
  (its hour, its prompt, its limits), but does not make new ones.
- The test: if someone asked for it, it is an event. If it is how Swim keeps itself running, it is a routine.

## The event

- One type, `event`, a core record type (VISION, Records): `.swim/records/event/<id>.json`,
  through the records gate like tasks.
- Fields (built): title, start, end, `owner`, `alert`, a note, done, `rrule`, `agent`, and links: thread, task; for one date of a series, `series`, `occurrence` and `cancelled`. Later: people.
- **`agent`**: the specialist the event belongs to (`swim/hire.py`). It fires into its thread with that agent, or
  starts one with it, and is removed with the agent.
- **start**: "2026-11-14T10:00" in the Mac's time zone (or with an offset), or a day alone for the whole day.
- **`owner`** says who it is for: `you` (the owner) or `agent`, the agent of its thread (Main or the
  specialist the thread is with), as on a task.
- **`alert`**: minutes before the start, 0 at the start. A whole-day event counts from 9 in the morning.
  With none (null), an owner's event is only shown on the calendar; an agent's still runs at its start (the alert is
  the owner's notification, never whether an agent works).
- A reminder is an event with an alert. There is no separate kind.
- **`by`**: who made it, the owner or an agent and the thread it came from.

## Repeating: a series, as Google Calendar keeps them

Built (`swim/rrule.py`, `swim/series.py`). The owner and the agents use the same knobs: an agent is
fallible like a person, so it is asked what a person is asked.

- A repeating event is a **series**: one record holding the rule, `rrule`, in iCalendar's RRULE text (RFC 5545),
  the format Google, Outlook and Apple use, so an outside calendar's rule passes as it is. A subset is read:
  FREQ (MINUTELY, from every 5 minutes, to YEARLY), INTERVAL, BYDAY (1MO, -1FR in a month), BYMONTHDAY, BYHOUR (an hourly series kept to those hours, or a daily one at them), COUNT,
  UNTIL. A rule with another part is refused, naming it: the subset grows when a rule needs it.
- The dates are worked out from the rule, not stored. One becomes a record of its own (`series`, `occurrence`:
  the date it stands for) when it fires, or when it is edited or cancelled alone. It has its own state: done or
  not, its thread, its alert.
- Editing or removing a series says which dates (`scope`): `this` (only that date), `following` (the series is
  split: the old one ends before it, by UNTIL, or by COUNT cut in two; a new one starts there) or `all`. Edited
  dates to come follow an `all` or a `following` change, unless it moves the dates (start, end, rule): then they
  go, as the dates they stood for did. Without a scope, a change to a series is refused, saying why.
- A missed date is not fired one by one: when the clock looks, a series fires the last date that came due,
  once (a Mac off for a week fires one standup, not five). One more than a day late is not fired.
- A series an agent makes ends (COUNT or UNTIL) or belongs to an agent (`agent`), and is removed with it.
- Not yet: active hours ("only 9 to 19"), stop conditions ("until the build is green"), a last message when a
  series ends, EXDATE and RDATE (a date taken off is a cancelled record instead).

## When an event comes due

The heartbeat (ROUTINES, The clock) sees what is due. What happens depends on `for`:

- **For the owner**, when Swim holds the event (no outside calendar, below): an alert.
  - In the browser, a notification (the Notification API), as long as a Swim tab is open.
  - In the desktop app, a macOS notification, which respects Focus. Clicking it opens the event or its thread.
  - The event's thread, if it has one, is marked Needs you and moves up the inbox.
  - Snooze (10 min, 1 h, tomorrow) and Done, from the notification and from the calendar.
- **For an agent**: a run (ROUTINES, Runs). The event's note is the instruction; the run replies in the
  event's thread, or starts one. "Thursday: has the client answered?" lands where the promise was made.
  An agent's run may raise an alert for the owner when its result needs them.
- Missed while Swim was not running (Mac asleep, app closed): on wake, an owner's alert shows once,
  marked late. An agent's event runs once, unless it repeats faster than it was missed (an "every 10 min"
  check skips to the next one).

## Swim is the fallback

An event lives in one place. If the owner has a calendar, that is where it lives; Swim holds it
only when there is no calendar to hold it.

- Google Calendar, iCloud and the like, connected once in Settings through Composio (VISION, Access) and
  ticked per workspace, the way mailboxes will feed the Inbox. One of the ticked calendars is the
  workspace's **calendar to write to**.
- **Events for the owner** (a meeting, "remind me Thursday at 10 to call Paul") are written to that
  calendar, never kept in Swim as well. Its own app does the alerts, the repeats and the sync to the
  phone; Swim does not warn a second time. With no outside calendar, Swim holds the event and alerts itself.
- **Events for an agent** ("Thursday: has the client answered?", "recheck the build every 10 minutes")
  stay in Swim: an outside calendar cannot wake an agent, and they would clutter the owner's day.
- Agents are told so in their instructions: look for the workspace's calendar first, write there,
  and fall back to Swim's `event` records only when there is none.
- Writing to an outside calendar is an outward action and goes through approvals. The owner can allow it
  once for good, per calendar, as with any tool.
- Reading: outside events come in by a plain mapping, with no model, and are kept in the index only:
  they can be fetched again. A nightly reconciliation (ROUTINES) and a fetch when the panel opens keep them fresh.
- An outside event can still be handed to an agent ("before each meeting with a client, prepare a
  brief"): Swim keeps an agent's event that points to the outside one, not a copy of it.
- An outside calendar's own repeat rules are used as they are; "move just this one" becomes the
  calendar's own exception.

## The panel

Built (`swim/calendars.py`, `web/calpanel.js`).

- Calendar is a panel, switched on per workspace in Preferences, like the Backlog. Zero has it too.
- A week, Monday first, beside the agenda of what comes next ("Next"); a click on an event shows it (where, guests,
  description, Join, Open in Google, its thread or its task). Day and month views: later.
- The hours run down the left in one column per time zone: this computer's, then each zone the owner adds under
  Calendars (Zero's `.swim/calendar-zones.json`, the same on every calendar).
- Three layers, each hidden with a click: **Connected** (the outside calendars: Google, Outlook), **Swim** (Swim's events: the agents', and
  the owner's when there is no outside calendar) and **Due** (the backlog's tasks on their due day). A series that
  comes back within the day (every hour) shows once a day at the top, with how many times it runs.
- System routines (ROUTINES) are not shown yet.

## Which outside events a workspace takes

- A workspace reads the calendar accounts ticked for it (Access): Google Calendar, and Outlook (Microsoft 365, where
  Teams meetings are; one entry of `PROVIDERS` in calendars.py each, Outlook read through Microsoft Graph by Composio's
  proxy). A Microsoft Teams connection does not reach the calendar (Microsoft gives it no calendar permission): the same
  account connected as Outlook does. Each of their calendars is, for this
  workspace (`calendars` in its workspace.json, set under Calendars in the panel): **Whole** (every event), **By rules**
  (only the events a calendar filter catches) or **Off**. Until the owner says, the account's own (primary) calendar is
  **Whole**, since ticking the account says the workspace wants it, and its other calendars (shared, holidays) are **Off**.
- A calendar filter (records type `calfilter`) is learned as a mail filter is: conditions on an event's title,
  description, guest (name or address), domain (of a guest or the organizer), organizer, where, calendar; is, contains
  or ends with; all or any. A step (on Haiku) reads the events of the calendars taken by rule that no filter catches,
  and proposes rules for those about the workspace (its project.md); Python tests each one on the events held (it must
  catch what it was made for, nothing the owner turned down, and not most events); the owner adds it or dismisses it
  with a comment, which the next step reads. The step runs once a day, when a calendar is set to By rules, and on
  "Propose rules now".
- Zero shows every calendar of every account (each can be hidden), every workspace's Swim events and due tasks. An
  event a workspace takes wears that workspace's colour; the rest, its calendar's own. The same event in two calendars
  or two accounts (a shared calendar, an invitation) shows once.
- The service is the truth, both ways (Google here stands for Outlook too). The week on screen is read from Google's API when it is shown (each calendar in
  parallel, kept 20 seconds), and what the owner does in the panel is written to Google's API at once: drag an event to
  move it (to another day too), its bottom edge to lengthen it, click an empty hour to make one (nobody invited), rename
  or delete it beside. A change to an event with guests asks whether Google should tell them (Outlook tells them by
  itself; deleting there asks whether to cancel the meeting, its guests told, or only delete it). One date of a repeating
  event changes alone. A read-only calendar cannot be changed. Swim's own events move the same way, in Swim.
- The copy kept is for what cannot ask Google at every look (the list of calendars, the rules), and shows a calendar
  Google does not answer for, marked as such. It is a plain mapping through Composio's API, no model: each account's events from 35 days back to 120 ahead,
  kept once in Zero's `runs/calendars/<account>.json` (never committed), read again when the panel opens and they are
  more than 15 minutes old, and by the routine every 10 minutes for the workspaces with the panel. A week outside that
  window is read when shown, and kept in memory.

## Notifications: the meetings that ring

Built (`swim/rings.py`, `web/rings.js`).

- A notification is a reminder of a Google event the owner is invited to (an attendee, not declined): at each reminder
  Google holds for it (its own popups, or its calendar's defaults), and always 2 minutes before it starts. An event with
  no guests (a block of time, a note to self) does not ring.
  A colleague's calendar the owner follows does not make them a guest: Google marks the colleague as "self" there, so
  only a meeting where one of the owner's own addresses (each account's main calendar) is invited rings.
- It shows wherever the owner is in Swim, whatever workspace: just above the message box, on the screensaver, and once
  as a Mac notification (the 2-minute one stays until answered). Every account is read, panel or not: the next 3 hours
  live from Google every 4 minutes, by the calendar routine.
- A click on it opens the event, on the right of the Calendar of the workspace it belongs to (the first whose Calendar
  takes it, else Zero). Join, with its camera, opens the meeting at once in that workspace's browser, in the projector,
  without going through the Calendar (its own sign-ins; outside the desktop window, a new tab) (the Meet link, or a Zoom or Teams address in
  its place or description); with none, Open shows it in Google. Dismissed, it is quiet until its next reminder, and the
  2-minute one still rings.
- In a meeting, leaving its workspace (or closing the projector) does not leave the meeting: it floats in a small window in
  a corner, above everything, still live. Coming back puts it in the projector again; closing the small window brings you
  back to it in Swim.
- Swim's own alerts (`clock.py`: the owner's events kept in Swim) still show top right. Later: one place for every kind.

## Zero and the workspaces

- A workspace's calendar shows its own events and the outside calendars ticked for it.
- Zero's calendar shows every workspace's, in their colours, plus its own: Zero sees every project and
  changes nothing in them (VISION, Workspaces). A personal reminder with no project lives in Zero.

## Storage

- `.swim/records/event/<id>.json`: series and events that are due or edited. Committed.
- What fired and when, snoozes: `.swim/runs/calendar.json`. Not committed, so the clock never makes commits.
- Outside events: the index only. The owner's events, when there is an outside calendar: there, not here.

## User stories

- "Remind me Thursday at 10 to call Paul" pings my Mac on Thursday at 10.
- "Ping me Thursday if the client hasn't answered": on Thursday the agent checks, and only alerts me if not.
- A weekly chore shows every week on the calendar; I tick each one off, and a missed one stays overdue.
- I move one meeting of a series without touching the others.
- My Google calendar and my agents' plans are in one view, per project, and all together in Zero.
- An agent watches a deploy every 10 minutes for up to 2 hours, replying in its thread; I see it on
  the calendar and can stop it.
- Before each client meeting, the agent drops a brief in the thread.

## Order

1. Built: the `event` type, one-off only, and a task's `due`. The clock (`swim/clock.py`, every 30 seconds,
   one per `SWIM_HOME`). Alerts to the owner: a card top right of every page (Done, 10 min, 1 hour, Dismiss)
   and a browser notification, which the desktop app shows as a Mac one. Missed alerts fire once, late;
   ones more than a day old are skipped.
2. Built, simply: an agent's event becomes a pending message in its thread, signed Calendar, and the thread's
   agent takes a turn on it. With no thread, it starts one with Main.
3. Runs apart (`apart`, on by default for an agent's series): each date runs in a run thread of its own, started from
   the note and the series' last reports (`clock._run`), so a run never reloads the past runs' conversation. Its reply
   goes to the event's thread as a report (`agent._report`, a message with no turn, `report` on it), where the owner
   follows up; that thread's agent is told the reports it has not seen at its next turn (`agent._reported`). The run
   shows under that thread (`reports` on the run, `threadUp` in `web/inbox.js`), branches from the folder and merges
   there, and is suggested for archiving once it reported, unless it waits on the owner.
3. Built: series (above), with this / following / all for the owner and the agents alike.
4. Built: the Calendar panel, a week and the agenda, with Zero's view across workspaces.
5. Built: reading Google calendars through Composio, per calendar whole or by rule. Writing the owner's events there is
   built for the event card (cards.py). Next: notifications (one place for every alert, where it goes, quiet hours),
   day and month views, dragging an event to move it.

## Open questions

- Answered: a task has a due date of its own (a deadline belongs to the work), shown on the calendar's day.
  An alert or a block of time for it is an event linked to the task.
- Answered: an event lives in one place. With an outside calendar the owner's events are written there and
  its app does the alerts; Swim holds them only as the fallback.
