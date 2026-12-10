# Swim — concepts

The handful of ideas Swim is built from, what each one is, and where it lives in the code. Read this first; the
[vision](VISION.md) says where each one is going, and [CLAUDE.md](../CLAUDE.md) maps every module.

```
 You ──┬── Zero (sees every workspace, starts threads in them)
       │
       ├── Workspace "Kestrel"  (a folder; Swim keeps its state in .swim/)
       │     ├── Threads ── each one an agent + a git branch ── merged into the folder when done
       │     │     └── Blocks in replies (plan, questions, confirm…) · Projector beside it
       │     ├── Agents: Main + specialists who learn
       │     ├── Knowledge (pointers to sources) · History (what each thread did)
       │     ├── Records: tasks (backlog), events (calendar), habits, filters… through one gate
       │     └── Access: the accounts, tools and keys ticked for this workspace
       │
       └── Workspace "Lambi" … the same shape, every time
```

## Workspace

**One project, one folder.** A workspace is a folder on your computer: a code repo, a business's documents, an
empty folder for a new idea. Swim keeps everything it knows about it in a `.swim/` subfolder (threads, knowledge,
records, history), and never writes anywhere else in the folder on its own. Removing `.swim/` removes the workspace;
moving the folder moves it.

Each workspace has a colour and a number, its own agents, knowledge, principles, panels and outside access. Nothing of
one workspace reaches another unless you say so.

*Example: `swim add ~/code/kestrel --name Kestrel`. Main reads the README, writes what it learned to the knowledge
base, and sets one "Launch" button that starts the whole project.*

Code: `swim/store.py`, `swim/setup.py`.

## Zero

**The workspace for everything else, and the one that sees all the others.** Zero is always there, numbered 00. It
handles what belongs to no project (your mail that no workspace takes, your calls, your day), reads every other
workspace, and starts threads in them. It routes work; it does not do a project's work itself.

*Example: from the quick bar (Option+Space) you say "the Kestrel pricing page has a typo in the Pro tier". Zero starts
a thread in Kestrel; Kestrel's own agent fixes it on its own branch; you follow it from Zero or from Kestrel.*

Code: `web/across.js`, `swim/quick.py`, `swim/briefing.py`.

## Thread

**A conversation with an agent, and a branch of work.** You talk to agents the way you write to people: one thread
per subject. When the workspace's folder is a git repo, each thread works in its own copy of the folder (a git
worktree, `.swim/worktrees/<thread>/`) on its own branch, `swim/<thread>`. Ten threads can work at once without
touching each other, and the folder changes only when a thread is **merged**: by its agent once the work is done
and checked, or by your click. A thread can split into **sub-threads**, each on a branch started from its parent's
work and merged back into it.

A thread that has reached its goal is **archived**, which writes its entry in the workspace's history.

*Example: "Add a dark mode to the settings page." The agent plans, edits, runs the tests on its branch, merges, and
suggests archiving. Meanwhile another thread in the same project is rewriting the onboarding.*

Code: `swim/store.py`, `swim/agent.py`, `swim/branchoff.py`.

## Agent

**Claude Code, running headless on your own subscription.** Each workspace has a **Main** agent, named after it
(Kestrel's is Kestrely). You can also hire **specialists**: an agent is a folder that grows (a brief, its own
skills, a cheatsheet it writes for itself, notes on your feedback), so it gets better at one kind of work the way a
freelancer does. A specialist can be general (hired in any workspace, keeping what it learns about a project in that
project) or belong to one workspace.

Agents keep working when you close the window or restart Swim. A **skills library** is in every agent's reach.

Code: `swim/agent.py`, `swim/agents.py`, `swim/hire.py`.

## Blocks

**Replies you answer with a click.** An agent's reply is not only text. It holds blocks that Swim draws as cards:

| Block | What you get |
|---|---|
| `plan` | The steps of the work, ticked as they are done |
| `questions` | Questions one at a time, with options |
| `tradeoff` | Options side by side, with what each one commits you to for good |
| `confirm` | Go ahead / Don't, before anything leaves the computer or cannot be undone |
| `approve` | A plan to approve before a large piece of work starts |
| `checks` | The tests and builds the agent ran, passed or failed, with Fix it |
| `later` | Ideas for later, added to the backlog with a click |
| `email`, `message` | A mail or a LinkedIn reply, edited in place, sent or drafted by you |
| `connect` | An outside service the agent needs, connected right there |
| `event`, `person`, `actions` | A meeting, a contact, changes to tasks and the calendar, applied with a click |
| `svg`, `mindmap`, `chart` | Drawings in the conversation |
| `<a2ui>` surfaces | A small form or interface the agent builds for the moment ([A2UI](https://a2ui.org/)) |

You decide; the agent does the typing. Nothing is sent, published or paid without your click.

Code: `swim/blocks.py`, `swim/cards.py`, `swim/compose.py`, `swim/surfaces.py`, `web/blocks.js`.

## Projector

**The panel beside the conversation, where the work is shown.** An agent projects what it made: an image, an HTML
page, a table, a document (edited live), a video, or a site it started. The one or two pieces a thread is about (the
spec, the mockup) are pinned as **artefacts**. In the desktop window the projector also holds a real **browser**,
the workspace's own, where agents check the pages they build and, for services with no API, act for you (the
**pilot**: the final click, Submit or Pay, is always yours).

Code: `swim/projector.py`, `web/projector.js`, `swim/pilot.py`, `desktop/`.

## Knowledge: pointers, not copies

**What a workspace knows, kept so it cannot go stale.** A source is dated and never changes: a recorded call, a
thread's messages, a mail, a document, a web page. Swim keeps no copy of what a source says, only that it says
something about a subject, and where. The **index** (`.swim/knowledge/index/<subject>.md`) is one page per subject,
each line a pointer to a passage:

```
- 2026-11-11 · call with Jane Park · pricing: free cap or paid tier → [turns 40-52](swim:call/<id>#40-52)
```

Agents read the passage before they cite it or decide on it. What is not a copy of a source (the vision, how the
project runs, research) stays a plain document in the knowledge base.

Code: `swim/sources.py`, `swim/routes/knowledge.py`.

## History

**The project's changelog, written for you.** Archiving a thread writes one entry: what it decided and what it did.
Past days, weeks, months and years are compacted into digests of a few lines. You read it as an overview; agents read
it when a past decision matters.

Code: `swim/history.py`.

## Records and the gate

**A workspace's typed data, and the one door it goes through.** A record is one item (a task, an event, a habit, a
mail filter, an invoice), stored as one JSON file in `.swim/records/<type>/<id>.json`. Every write, by you, an agent
or a source, goes through one **gate** that checks it against its type and refuses what does not fit, with the
reason. Agents' writes to records apply at once: they are the live state of the project, not work waiting for a merge.

- **Tasks** make the **backlog**: goals, groups, tasks and subtasks, with what blocks what. A thread's plan is task
  records too.
- **Events** make the **calendar**: for you (a reminder) or for an agent ("Thursday, check whether the client
  answered"), one-off or repeating.

Code: `swim/records.py`, `swim/backlog.py`, `swim/series.py`.

## Panels

**An interface built for one kind of job, over the workspace's records.** The Inbox is the first; the Backlog, the
Calendar and Administration (the books: invoices, payments, tax filings) are switched on per workspace. A panel keeps
no data of its own: it describes records and shows them, so panels stay compatible with each other.

Code: `web/tasks.js`, `swim/calendars.py`, `swim/books.py`.

## Steps

**Where a model has to return typed data.** A step is a [DSPy](https://dspy.ai) signature (typed inputs, typed
outputs) whose model call is one Claude Code run with every tool off, paid by the same subscription. Steps write
history entries, name threads, sort mail, read receipts, propose filters. Python checks what a step returns and does
every sum: a model proposes, it never adds up.

Code: `swim/steps.py`.

## The clock: events, routines and habits

Three ways something happens without you asking at that moment:

| | Made by | Example |
|---|---|---|
| **Event** | you or an agent, for someone | "Remind me Thursday at 10 to call Paul" |
| **Routine** | Swim itself | **Dream**, each night: archive what is resolved, index the day's sources, tidy the backlog |
| **Habit** | you, often on an agent's proposal | "Whenever a thread is merged, run the tests" |

Code: `swim/clock.py`, `swim/dream.py`, `swim/habits.py`.

## Access

**What a workspace may reach outside, ticked per workspace.** An account (a mailbox, a calendar, a Slack) is connected
once, through [Composio](https://composio.dev), and is off in every workspace until you tick it there. The same goes
for MCP servers (Figma, Supabase…), command-line tools (`gh`, `railway`…) and keys. An agent never holds more than
its workspace was given, and your own logins on the computer are never its.

**Approvals**: every tool has a preference (allow, ask, deny), set globally, per workspace, or for one thread. A call
that cannot be taken back is always put to you.

Code: `swim/access.py`, `swim/composio.py`, `swim/catalog.py`, `swim/clis.py`, `swim/permissions.py`, `swim/gate.py`.

## Inbox: mail, calls and messages

**Everything that comes in, sorted into the workspace it is about.** Mailboxes (Gmail, Outlook), recorded calls and
LinkedIn messages are read once and **routed**: a project sees only the mail something lets in (a contact of the
project, a conversation you wrote in, a filter). **Zero** takes the rest. Filters are plain conditions, proposed by a
step from your Right or Fix, tested by Swim on the mail it holds, and kept only with your click.

Code: `swim/mail.py`, `swim/routing.py`, `swim/calls.py`, `swim/sessions.py`.

## People

**One address book for every project.** The same person turns up in several projects, so People are kept once, in
Zero, and linked to the workspaces they matter to. A person's page reads as a brief: what we know, what is coming
up, and one timeline of interactions that point to where they happened.

Code: `swim/people.py`, `swim/portrait.py`, `swim/directory.py`.

## Where you meet Swim

- **The web app**, at `http://127.0.0.1:4747`: plain HTML, CSS and JavaScript, no build step.
- **The desktop window** (Electron), which adds the browser in the projector and keeps several screens in place.
- **The quick bar**, Option+Space from any app: ask Zero anything.
- **Voice**: talk with a thread out loud (Gemini Live as the ears and mouth, the thread's agent as the brain).
- **The phone**, at `/m`: every workspace's threads in one list, answered with a tap.
- **Remote mode**: Swim on an always-on machine, reached over Tailscale, so agents keep working when your laptop
  sleeps ([HOSTING.md](HOSTING.md)).
