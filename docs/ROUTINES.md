# Swim — routines

Status: thinking, not built. Nothing here is decided until the owner says so.

How Swim keeps itself running without being prompted: the clock, system routines and their runs.
Read `VISION.md` first; this expands its "Agent clock and memory" section.

What the owner or an agent sets for someone ("remind me Thursday", "every Monday, send me the sales",
"recheck the build every 10 minutes") is not a routine: it is an event, in `docs/CALENDAR.md`.
Both use the clock and the runs described here.

## One mechanism

- The **heartbeat** is the server's own tick, every 30 to 60 seconds. It never calls a model.
  It reads what is due (routines here, events from the calendar) and cheap conditions, and starts runs.
- A **routine** is a system automation shipped by Swim: Dream, Housekeeping, the history
  digests, nightly reconciliations (people sources, outside calendars, the record index), later Dispatch
  for email. Each has triggers, the agent that runs it and a few policies.
- The owner does not write routines. They turn each one on or off, per workspace or everywhere, and adjust
  it: its hour, its prompt, its limits, what it may touch. Swim ships the defaults; the owner's
  adjustments are kept apart from them, so an update of Swim keeps them.
- A **run** is one firing of a routine, or of an event for an agent. **A run is a message**: it replies
  in an existing thread or starts a new one. The thread stays the one object; the message is the unit of activity.
- The agent's "heartbeat" in VISION (waking to see what needs doing) is no routine. An agent with a plan carries it
  out turn after turn (`swim/onward.py`: the turn after a turn, started when a turn ends, never by a timer), and what it
  does at a rhythm is an event of its own on the calendar. A routine that nudges stalled threads (once planned here as
  Check-in) is not needed: a thread that stalls says so and waits for the owner. **Dream** is a routine.
- The best tools converged on this. Paperclip treats a timer as one way to wake an agent. OpenClaw
  replaced its special heartbeat with ordinary scheduled jobs. Hermes has one cron store, one tick a minute
  and a fresh session per run.
- Already built, ahead of the rest: the history routine (`swim/history.py`), which compacts past
  periods every hour on its own thread. It moves onto the clock when the clock exists. And Tidy
  (`swim/tidy.py`), which each night offers to archive the threads that look finished.

## Runs

### Where the message goes

- **The routine's home thread**: Dream, a reconciliation's report. The first run starts the thread,
  later runs reply in it, like a daily email thread.
- **Chosen by the run**: a run replies in whichever thread it is about. A run may post one
  message per thread it touches, with a cap, or one summary in its home thread linking to them.
- **Nowhere**: a routine with no model (Housekeeping, a reconciliation with nothing new) posts nothing.
  The ledger records it as quiet.
- An event's run goes to the event's thread (CALENDAR).

### Two kinds of run

- **Report run** (the default). Runs outside the thread, in its own fresh session, mostly reading,
  with no worktree. Its only output is the message it posts.
- **Work run**. A turn of the target thread's own agent: the run adds its prompt to the thread
  as a pending message and `agent.start` does the rest (the thread's session, its branch, the commit
  at the end of the turn). For runs that change code.

### The message

- A new role, `routine`. `who` is the routine's or the event's name; the message carries its id, the run id
  and the occurrence time. It has its own Life icon, apart from the owner and the agent.
- It can mark the thread unread or Needs you, and can raise a notification.
- A routine's history is a list of links to messages (thread and position), not to threads.

### Edge cases

- **The thread's agent cannot see a report message.** Claude Code resumes its own session, so a message
  posted from outside is not in its context. The next turn's input must include it: "Since your last
  turn, Dream posted: …".
- **The thread's agent is working.** A report message waits for the turn to end, or is posted and folded
  into the next turn. A work run joins the same pending input: `agent.start` already gathers pending messages.
- **The thread is archived.** A reply brings it back to the inbox, like email.
- **The thread is merged.** A work run starts a new thread: its branch is done.
- **The thread is gone.** Start a new thread.

## What a routine is allowed

- The prompt lives in the code; a workspace can override it.
- Each routine runs with a narrow fixed profile: Dream may write only to `knowledge/`, Housekeeping touches
  only `runs/` and merged worktrees, a reconciliation writes only the records of its source.
- Runs cannot create routines, nor events that repeat. Hermes blocks this too.
- What a trigger brings in (a webhook payload, an email) is data, never instructions.
- VISION's "every agent has a clock" is the routines that agent runs and the events for it, listed on its page in Agents.

## Triggers

- **Schedule**, stored as structured data, not cron strings: "nightly 03:00", "every 2h", "weekdays 08:00".
  The same form as the calendar's repeat rule, so one piece of code reads both.
  Optional active hours. A time zone, fixed or following the Mac.
- **Swim events**: a thread finished, was merged, or has waited on the owner for N hours;
  knowledge changed; new commits in the folder. What reacts to an action rather than a time is a habit
  (`HABITS.md`), which already hears the first two; routines should move onto the same announcements.
- **Run now**, with a dry run.
- **Later**: webhooks and email. They need an address reachable from outside, and the server is
  local only, so they wait for the remote VM.
- **Conditions**: a cheap check, with no model, decides whether to wake the model at all:
  "anything new since the last run?". Most Dreams should stop here. This is the biggest cost lever.

## The clock

Shared by routines and the calendar.

- **Wall clock, not timers.** Each tick works out what is due from the saved `next_run_at`.
  Long sleeps and timers break when the Mac sleeps.
- **At most once per occurrence.** Advance and save `next_run_at` before starting the run, and keep a
  ledger keyed by routine (or event) and occurrence. Every occurrence is run or logged as skipped with a
  reason: "Mac asleep", "deferred: usage 85%", "nothing new".
- **Asleep at the hour** (decided by the owner, for every routine and calendar task): a run due while the
  computer slept runs as soon as it wakes. A daily run is due when it has not run since its last hour.
- **Missed runs.** Default: skip, or collapse everything missed into one catch-up run. Hermes allows
  half the period, between 2 minutes and 2 hours, before a run counts as missed. A nightly reconciliation
  runs once on wake; an hourly check just skips.
- **Overlaps.** Default: coalesce. A tick that comes while the routine is still running queues one follow-up.
- **One clock per `SWIM_HOME`**, held by a lock file (`fcntl.flock`). Worktree servers on other
  ports and `os.execv` restarts would otherwise fire twice. Off by default under pytest.
- **Limits.** A cap on runs at once. A run stops after N idle minutes. Login and rate-limit errors retry
  with backoff. After 3 failures in a row the routine pauses and says so in its home thread.
- **The owner's work comes first.** Swim already reads Claude Code's `rate_limit_event`: routines wait
  while the five-hour window is above about 80%. Runs set for the same minute are spread out.
  Each run's token use is kept and shown.
- **No unattended approvals.** The gate waits for an answer with no time limit, so a 3 a.m. run that
  asks would hold a process forever. Runs get a permission profile that never asks, or a short
  wait that ends in a refusal and a Needs you on the thread.

## Storage

- Shipped routines live in the code. The owner's adjustments: `.swim/routines/<id>.md`, frontmatter for
  on/off, schedule and policies, the body an override of the prompt. Committed. Edited like a Knowledge file.
- `.swim/runs/routines/<id>.json`: `next_run_at`, the last status, the ledger and the lock.
  Not committed, so the tick never makes commits.
- `$SWIM_HOME/routines/`: the adjustments that apply everywhere, and the routines that run in Zero.

## On the Mac

The Python server holds the state; Electron is only a window. Today `swim app` stops the server it
started when the window closes, and closing the last window quits. The clock needs the server to outlive the window.

1. **The clock lives in the Python server**, a thread started from `lifespan` beside `resume_all`.
   Never in the page or in Electron: App Nap throttles timers in background windows.
2. **Closing the window does not quit**, as on any Mac app. A menu bar icon shows what is next,
   "Pause all" and what needs the owner. The Dock badge counts Needs you.
3. **Background running, opt-in in Settings**, with a LaunchAgent in `~/Library/LaunchAgents/`
   (`RunAtLoad`, `KeepAlive`). The window already attaches to a server that is listening. launchd restarts
   a crashed server, and "Restart Swim" still works because `execv` keeps the process.
4. **Sleep.** Nothing runs while the Mac sleeps. A wake shows as `time.time()` moving further than
   `time.monotonic()`, which pauses during sleep on macOS. After a wake, wait a minute or two for the
   network and the login to come back, then apply the missed-run policy.
5. **Stay awake during a run** with `caffeinate -i -w <pid>`, built into macOS. Heavy routines can
   require the power adapter (`pmset -g batt`).
6. **Notifications** only for runs that need the owner or have a result. Respect Focus; allow quiet hours.
   The calendar's alerts go through the same path.
7. **The limit.** With the lid closed nothing runs. The real answer is the remote VM in VISION.
   If the lock is a lease held by whoever runs the clock, the VM can take it later and the laptop steps aside.

## The routines

- **Housekeeping** (no model): prunes old `runs/` and the worktrees of merged threads.
- **History digests** (built): compacts each past day, week, month and year.
- **Reconciliations** (nightly, no model unless the input is messy): people sources (Contacts, LinkedIn),
  outside calendars, the record index rebuilt from the files.
- **Dream**, built as **Noctambulist** (`swim/noctambulist.py`): each night, archives resolved threads, indexes, tidies the backlog and People. Below.
- **Check-in**: dropped (2026-12-29). Hermes, OpenClaw and Claude Code all moved from a timer that nudges to a turn that
  follows a turn; Swim does the same in `swim/onward.py` (research: `research/agents/keep-going.md` in Swim's knowledge base).
- **Mail read** (built, `swim/mailread.py`): every 10 minutes and after each fetch, each new conversation is read
  once by one step that follows the mail manifest: its kind, its workspaces, its priority panel. Replaced the mail
  rules Zero learned by itself (one per cold sender) and, before them, the nightly mail triage.
- Later, **Dispatch**: sorts incoming email into the right workspace's inbox.

## Dream

Built as Noctambulist (`swim/noctambulist.py`), ahead of the clock: each night it archives the threads resolved and untouched for 7 days
(Python, no model), then one turn of Main in the workspace's Noctambulist thread indexes what came in, brings the backlog up to
date and checks People. What follows is the thinking it started from.

- Reads the threads since the last dream (transcripts are the ground truth), the knowledge files,
  and the doctrine (read only).
- Writes only to `.swim/knowledge/`, as one commit per dream. Replies in its home thread:
  "3 files updated, 1 merged", with the diff and an Undo that reverts the commit.
- Keeps the index small: every knowledge file's summary goes into every prompt. Merges files, moves
  detail down, never lets the knowledge base grow bigger than its sources.
- Files the owner edited by hand are proposed changes, never rewritten. Never edits the doctrine.
- Runs only after N new turns, only when the workspace is idle (thread agents also write to
  `knowledge/`), and on a cheaper model: consolidation does not need the big one.

## Interface

- Routines are settings, not a page of their own: in Settings for everywhere, in a workspace's
  Preferences for that workspace.
- The list: each routine, the schedule in words, the next run, the last result as a Life icon,
  an on/off toggle. Opening one: its prompt (with Reset to Swim's), its schedule, its policies under
  "If it misses, overlaps, hits a limit", its runs (each a link to its message), Run now.
- Their runs show faded on the Calendar panel (CALENDAR).
- In the inbox, a thread a run replied in is unread and moves up like any thread. Quiet runs add nothing.

## User stories

- Overnight, Dream tidies each active workspace's knowledge; I see the diff and can undo it.
- An agent carries its plan out by itself, and a thread that stalls says so (built, `swim/onward.py`).
- Housekeeping prunes old logs and worktrees without calling a model.
- My contacts and calendars are reconciled each night without my asking.
- I move Dream to 2 a.m., or switch a routine off in one workspace, and an update of Swim keeps that.
- I see why a routine did not run, and what each routine costs.
- I pause everything for a holiday, or one workspace's routines.
- A restart or a wake never runs anything twice and never drops a run silently.

## Order

1. The clock and its lock, the ledger, report runs that reply or start a thread, Run now.
   The history routine moves onto it. Housekeeping. The calendar's first step builds on this.
2. Work runs, and run messages carried into the thread agent's next turn.
3. Dream, then the reconciliations. Conditions and waiting on usage. The owner's adjustments.
4. Background running: menu bar, closing without quitting, the LaunchAgent opt-in, `caffeinate`,
   wake detection, notifications.
5. Swim event triggers.
6. The remote VM takes the clock's lease; webhooks and email.

## Open questions

- Should closing the window keep Swim running, with the LaunchAgent as an opt-in?
- Answered: a routine in Zero may read other workspaces. Zero sees every project
  (VISION, Workspaces): it reads them, it does not change them. It is the one exception to workspace isolation.
- Answered: routines are Swim's only; what the owner or an agent schedules is an event (CALENDAR).
- Answered: no Check-in routine. **Heartbeat** is the clock; an agent's own going on is onward (`swim/onward.py`).

## Sources

- Paperclip, heartbeats and routines: https://docs.paperclip.ing/guides/projects-workflow/routines.md
- OpenClaw heartbeat (now ordinary jobs): https://docs.openclaw.ai/gateway/heartbeat.md
- Hermes cron internals: https://hermes-agent.nousresearch.com/docs/developer-guide/cron-internals
- Anthropic, components of agent memory (dreaming): https://anthropic.com/research/components-of-agent-memory
- Letta, sleep-time compute: https://letta.com/blog/sleep-time-compute
- Claude Code routines: https://code.claude.com/docs/en/routines
- Apple, scheduling timed jobs with launchd: https://developer.apple.com/library/prerelease/content/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html
- Electron powerMonitor: https://electronjs.org/docs/latest/api/power-monitor
