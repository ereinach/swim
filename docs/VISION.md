# Swim — vision

The place from which one person manages all their projects and entrepreneurial life.
A hybrid between a chat assistant (Claude / ChatGPT), an always-on agent (Hermes / OpenClaw) and a tracker (Linear).

Why one tool: managing many projects without dozens of licences and dozens of interfaces.
The hard part is the design, so design comes first.

This page says where Swim is going and why. What each piece is today (workspace, thread, agent, blocks, projector,
knowledge, records, steps…) is defined in **[CONCEPTS.md](CONCEPTS.md)**: read it first. Each section below links to
the concept it extends. Parts not built yet say so.

Status: built for one person, "the owner", who runs all their projects with it. Every record keeps a workspace id, so
more people can come later; there is no multi-tenancy or billing yet.

## Workspaces

Concepts: [Workspace](CONCEPTS.md#workspace), [Zero](CONCEPTS.md#zero), [Knowledge](CONCEPTS.md#knowledge-pointers-not-copies).

- One workspace per business or project.
- **Zero** is the general workspace, number 00, and it is special:
  - it lives inside Swim: its folder is Swim's own, not one the owner pointed at;
  - it is always there and cannot be removed;
  - its name cannot be changed. It is Zero;
  - it has powers no other workspace has. More are to come.
- Zero's first power: it **sees every project**. Its agent is told about all the workspaces and their
  open threads, and reads their folders, knowledge and conversations without asking the owner.
  It only reads: a project still changes only through its own threads, and each workspace's keys
  stay its own. It is the one exception to "a workspace agent has no access to the rest".
- Zero's second power: it **starts threads in any project**. Asked in Zero for work that belongs in a
  project, its agent opens a thread there. That project's own agent does the work, on the thread's
  branch, with the project's principles, knowledge and access; the owner follows it and merges it there.
  The two threads link to each other. Zero still changes nothing in a project itself.
- A thread in Zero can be promoted to a workspace ("turn this into Lambi"). The AI does it.
  The original thread is archived in Zero with a link to the new workspace.
- Each workspace has:
  - a **knowledge base**: information about the project, stored as md files. It keeps no copy of what a
    source says (a call, a thread, a mail, a document), only that it says something about a subject, and
    where: an index of pointers to dated passages that never change, so it cannot go stale. Agents read the
    passage before they cite or decide; a summary (what we know about a person) is a cache, written again
    from the sources. What is not a copy stays a document: the vision, how the project runs, research with
    its links (decided 2026-11-18, `swim/sources.py`);
  - **principles** and **directives**, attached to every thread and task in it;
  - an **access scope** for the outside world (see Access).

### A workspace is a folder

- Every workspace relies on the same structure. "Lambi" is laid out exactly like any other workspace.
- Adding or exporting a workspace should be as simple as adding or moving a folder on a Mac.
- Creating a workspace is pointing Swim at a folder, new or existing: "make a workspace from this".
- A folder that already holds a project is set up on the way in. Main reads the README and the files that
  say how the project runs, in a first thread. It writes what it learns to the knowledge base and sets the
  launch buttons: one button starts the whole project (its services, then the app), not one button per command.
- Everything Swim owns lives in one subfolder, `.swim/`. Swim never writes outside it on its own,
  so the files already in the folder are left alone and removing `.swim/` removes the workspace.
- Storage is a lightweight, portable database system that lives inside `.swim/`.
- `.swim/` is its own git repo that auto-commits. The auto-commits never touch the history of the
  host folder. If the host folder is itself a git repo, Swim lists `.swim/` in the host's
  `.git/info/exclude` when it creates the workspace.
- One exception to "never writes outside": when the folder is a git repo, Swim creates one branch
  per thread in it (see Threads). It never commits to the owner's branches on its own.
- The pointed folder is the workspace root that agents work in. It is not "one code repo":
  code repos, inside it or elsewhere, are still attached as resources.

### Resources

- From one workspace the owner manages several code repos, servers and so on.
- These are **resources**: things the workspace manages, attached to it.

## Threads

Concepts: [Thread](CONCEPTS.md#thread), [History](CONCEPTS.md#history), [Projector](CONCEPTS.md#projector), [Blocks](CONCEPTS.md#blocks).

- A workspace looks like an inbox. Each message is a thread.
- A thread is how the owner talks to agents, the same way they talk to people.
- A thread is made of discussion, tasks and subtasks, like Linear.
- Everything is essentially a task. An unread message is a task, and may contain a list of tasks.
- Every thread is its own branch. In a workspace whose folder is a git repo, a thread's agent works
  in its own copy of the folder (a git worktree inside `.swim/`) on a branch named after the thread.
  A thread can be started and never finished: its work stays on its branch and touches nothing else.
  The folder changes only when the thread is merged: its agent merges it once the work is done and checked, and asks
  the owner only when the merge conflicts.
- A message can be split into several threads. Each sub-thread has its own branch, started from the
  parent thread's work, and merges back into the parent.
- A thread that is done is archived. Its agent suggests it when the goal the thread was started for
  is met; archiving stays the owner's click.
- Archiving a thread writes its entry in the workspace's **history**: a compression of what the thread
  decided and what it did. History is the project's changelog, newest first. The owner reads it in
  History, next to Archived; agents read it when past work or a past decision matters, and Zero reads
  every project's. An entry is a file, `.swim/history/<thread id>.md`, written by one model call
  (a step) in the background. A thread that comes back to the inbox leaves History until it is
  archived again.
- History is read as an overview. An entry shows two lines, and a click opens its whole text. Once a
  period is over, a routine compacts it into a digest, `.swim/history/digests/<key>.md`: a day
  into 4 lines at most, a week into 6, a month into 10, a year into 26. History shows this week's
  days, this month's earlier weeks, this year's earlier months, then the years; a click on a digest
  opens what it was made of. The routine looks every hour, in every workspace, and calls a model
  only for a period that has no digest or whose history changed.
- A thread shows what it makes in the **projector**, a panel beside the conversation. Each thing shown
  is a **projection**: an image, a page, a table, a document, or a site the agent started. The agent
  projects from its reply; a projected file is a copy, kept as it was shown, so it outlives the merge
  and the archive. The browser is a projection too: it is the projector's own tab (a real browser in the
  desktop window). The owner keeps a projection worth keeping as a reference in the knowledge base.
- **Capture** (not built, to explore): what the owner browses becomes something to act on. Watching a
  video, they pause and write a note, kept with the moment and what was said there. Reading an article,
  they highlight a paragraph and stash it, with its address and its author. Each capture lands where it
  belongs (the workspace, the knowledge page, the person who wrote it) without the owner filing it. Zero
  sorts it, as it sorts calls, leaning toward the workspace on screen: rules learned from the owner's
  Right or Fix, one step for what is ambiguous. What a capture is for is the knowledge base: a capture is a
  source like a call, dated and kept as it was, and the index points to it from the subjects it touches,
  when the owner leaves the page or the video, and each night for what was missed. Nobody approves a
  pointer. A capture can also start something: a question, a task, a thread. It happens
  in the projector's browser, which is Swim's own; no extension for other browsers.
- Example: in Lambi, the owner starts a thread to build the app and explains the idea and specs.
  The AI answers with a rough plan of 14 tasks, some with subtasks. The owner says go, and it does it.

## Agents

Concept: [Agent](CONCEPTS.md#agent).

- A thread can be with one agent or with several.
- Agents are added to a thread the way people are added to an email.
- **General agents**: configured once in Swim, usable in every workspace.
- **Workspace agents**: belong to one workspace, work only there, and have no access to the rest.
- Every workspace has a **main agent** by default.
- Every agent has **skills** and **tools**.
- An agent is more than Main with skills: it **learns**. It is a folder that grows: its brief, its own
  copies of its skills, a one-page cheatsheet it writes for itself and reads on every turn, and notes
  (feedback, examples of work the owner liked, how they want things delivered). A specialist works like
  a freelancer who wants to be kept: it asks one specific question when it delivers, writes down what it
  hears, and edits its own skills. Its changes apply at once, are listed on its reply, and can be undone.
- Skills are added to an agent by address or upload. A **library** of other skills is within every
  agent's reach; a specialist adopts one to make it its own.
- A general agent keeps craft and the owner's preferences in its own folder, and what it learns about
  one project in that project, so nothing of a project travels to another.
- A thread is with Main or with one specialist. Main hands a specialist work by starting a sub-thread with it.
- Agents run on Claude Code / Codex **subscription tokens** attached to the workspace, not API keys.
- Agents run in a **remote VM**, so work continues when the owner's computer is closed.
  This must be planned for early in the solution design.

### Agent clock and memory

Concept: [The clock: events, routines and habits](CONCEPTS.md#the-clock-events-routines-and-habits).

Inspiration: Hermes / OpenClaw.

- Every agent has a clock.
- **Heartbeat**: the agent wakes on a schedule, without being prompted, to check what needs doing.
- **Dreams**: the agent periodically updates its knowledge and restructures it. Built as Noctambulist
  (`swim/noctambulist.py`), each night: the threads resolved a week ago archived, what came in during the day
  pointed to from the index, broken pointers fixed, the backlog brought up to date, People checked.
- Both are routines: system automations shipped by Swim, which the owner turns on, off and adjusts.
  The thinking is in `docs/ROUTINES.md` (not built yet).
- What the owner or an agent schedules for someone (a reminder, a repeating chore, "recheck the build
  every 10 minutes") is an event on the calendar, for the owner or for an agent. Every repetition is
  an event of its own. Global in Zero and per workspace, mixed with outside calendars and the routines'
  runs; alerts reach the owner's browser and Mac. The thinking is in `docs/CALENDAR.md`.
- What happens because something else did ("after a merge, run the tests", "after a package install,
  rehash") is a habit: when a Swim action happens, run a command, remind the agent, ask it for a turn or
  alert the owner. `docs/HABITS.md`.

## Access

Concept: [Access](CONCEPTS.md#access).

- Each workspace has its own scope for outside access.
  One workspace can reach email X and Y while another cannot.
- An **admin panel** defines the connections and toggles access per workspace.
- Third-party tools go through **Composio** (MCP), for now.
- It works like shared variables: an account (a mailbox, a Slack, a shop) is connected once, in Settings,
  and is off in every workspace until it is ticked in that workspace's Preferences.
- An agent never holds the key to the whole set. Each thread gets a Composio session limited to the
  accounts ticked for its workspace, and every action through it is a tool call that goes through approvals.

## Inbox and dispatch

Concepts: [Inbox](CONCEPTS.md#inbox-mail-calls-and-messages), [People](CONCEPTS.md#people).

- The home panel of a workspace is an inbox mixing messages from agents with the emails,
  WhatsApp messages and so on that relate to that project.
- When several projects share one channel (for example one email address),
  Swim dispatches each message to the right workspace inbox.
- In a project, mail is opt-in. A mailbox ticked in a workspace shows in its Inbox only the mail
  something lets in: a sender in People, a reply in a conversation the owner wrote in, or an IN filter.
  What nothing lets in stays out of sight there.
- Zero is the other way round: it handles all the mail and messages no other workspace took, so nothing
  is lost, and it filters out rather than in. On any conversation in Zero, Filter out has a step propose
  an OUT filter, which Swim tests and shows with the other conversations it would hide; the owner keeps
  it, or comments for the step to refine it. Zero has no nightly triage.
- Filters are programmatic: conditions on the sender, recipients, subject, body, labels or mailing list,
  each with why it matters and the messages it was made from. Swim applies them, never a model.
- The **triage** runs every night at 3:00, or as soon as the computer wakes after that. It looks at the
  last 48 hours of mail that stayed out and picks what the owner might need, preferring too many to
  too few. For each, it proposes a filter, or a change to one that exists, and Swim tests it on the
  mail it holds before showing it. The owner goes through the picks one card at a time: Filter in, Skip,
  or Spam, which also marks it as spam on the service. A modal asks when the workspace is opened;
  "Tomorrow" puts it off to the next triage, which adds what it finds. Built in `swim/mail.py`.

## Panels

Concepts: [Panels](CONCEPTS.md#panels), [Records and the gate](CONCEPTS.md#records-and-the-gate), [Steps](CONCEPTS.md#steps).

- A panel is an interface built for the data flow of one kind of job.
- Home (inbox), communication (focus on emails), administration, operations, marketing and more.
- A recruitment panel behaves like an ATS. A support panel behaves like a Jira bug tracker.
  Others: a CRM, a calendar, a kanban, a cold-email system, a sales dashboard, a writing tool.
- A workspace is the launch pad from which a whole project is managed, so each workspace has its own panels.
- A panel is either made by the owner (Main writes it in a thread) or installed from one that
  someone else shared. Both are the same thing.
- Each panel can hold its own sub-principles and sub-directives.

### Swim owns the data; a panel describes it and shows it

- Screens are cheap: an agent can write one. What lasts is the data and what it means.
- A panel never keeps data in a format of its own. This is what keeps panels compatible with each
  other and across installs, and what lets Swim define multiplayer once for all of them.

A panel is a set of contracts, all in a form Swim defines. Everything else follows from them:

- **Records**: one store per workspace, inside `.swim/`. A record is one item: a contact, a deal,
  an event, a task, a thread. It has a type, fields and links to other records.
  Any record can have a thread attached, to talk about it.
  - Built (`swim/records.py`): one file per record, `.swim/records/<type>/<id>.json`, and the gate.
    The files are the truth, so each change has a readable history and two people's changes can merge.
    An SQLite index built from the files, never committed, comes when a view or a large source needs it;
    data that is large and can be fetched again (orders) may live in the index only.
  - One type so far, the task: title, status, who does it, what blocks it, its thread, its parent task.
    A thread's plan is made of task records, so there is one kind of task.
  - The first panel is the Backlog. What is being worked on is a thread; what is promised for a time is
    on the calendar; the backlog holds the rest: what is not for now. An item leaves it by becoming a
    thread or by being put on the calendar, since saying when is what gets a thing done (research in
    the knowledge base, `research/organizing/tasks-vs-calendar.md`). What is for the future is written
    there, in the item's note (its plan, its research), not in the knowledge base, which holds what is
    true now, the vision and the strategy. Items wait on others (`blocked_by`, a list), and each says what
    it unlocks: many ideas grow worth doing once something else is done.
    A task has a kind: a goal (an outcome to reach),
    a group (tasks that go together) or a task; a task under a task is a subtask. A goal and a group
    show how far along they are. A task can start a thread, and then points to it.
    A workspace switches the panel on in its Preferences. Its screen is written by hand for now:
    it is not yet generated from the type, and the panel is not yet a folder of declarations.
  - The second panel is Administration, for a workspace that runs like a business: its books. Invoices (who
    owes what, who paid, what is late), bills, payments, the tax returns and when each is due, and the facts
    the business is asked for. It borrows what was already there: records and their gate, People for who the
    parties are, pointers for the proof behind each amount, the backlog for chasing a late payer, a specialist
    (the Bookkeeper) with its own rhythm on the calendar, and the owner's confirm before anything counts or
    leaves. Python does every sum; a model reads documents and proposes. A tax regime is data, so another
    country is an entry, not a rewrite. Where a tax office has no API, the agent fills its portal in the
    workspace's browser, and the final click is always the owner's.
  - Compartments: an agent is started with a signed badge that says which workspace and thread it
    speaks for. With it, every route of a workspace answers for that workspace only (Zero may read
    the others and start threads in them, nothing more), and the agent's writes to records carry
    its name. Limits: a call with no badge is taken as the owner's, the routes that belong to no
    workspace (people, settings, keys) do not look at the badge, and an agent with a shell on this
    computer can still open another workspace's files unless its tool permissions stop it.
    A hard wall needs agents that run apart from each other, which the remote VM is for.
  - People are the exception: the same person turns up in several projects, so they are kept once,
    in Zero, and each workspace sees the people linked to it. Built first, ahead of the record store
    (`swim/people.py`): a person, their links to workspaces and to other people, and a dated log of
    interactions. Sources (the Mac's Contacts, LinkedIn's export) fill it without overwriting what the
    owner wrote. Companies are still a text field.
  - A workspace's People is not a copy of every contact: it holds who the work is about. What the
    owner already knows waits in a directory (`swim/directory.py`): the address book's other people
    and everyone they wrote to in the last two years from the workspace's mailboxes. Searching People
    or adding a person looks there first, so a person is made in a click, with what is already known.
    A person's page reads as a brief: what we know (a step writes it from everything else,
    `swim/portrait.py`), what is coming up (the tasks and events that name them), and one timeline
    of interactions, mail conversations and the threads they came up in.
- **Types are data contracts**: a type says exactly what a record is: each field, its kind, its allowed
  values, whether it is required. Nothing is stored unless it fits.
  Swim ships a small core that every project has: thread, task, person, company, event, document.
  A panel may add fields to a core type, or add its own types under its own name (`shopify.order`).
  Types only grow: fields are added, never changed or removed.
- **Steps are signatures**: every place a model works on a panel's data is a named step with typed
  input and typed output: email → person + deal; discussion → list of tasks; person + campaign → email draft.
  The panel's sub-principles becomes the instructions of its steps. A step runs when asked or from a
  routine ("each morning, send the steps that are due"). Outward actions go through approvals.
- **Views come from the types**: Swim ships them: table, board, calendar, list, detail, chart, editor,
  graph. A field with a fixed list of values can be a board's columns, a date gives a calendar,
  a number gives a chart. A panel declares which views it shows over which types
  ("deals as a board grouped by stage"), with no code, so every panel looks and behaves like Swim.
  A custom view is the escape hatch: a sandboxed page that reads and writes only through the record API.
- **Sources map into types**: a source fills records from outside (Shopify, a calendar, files in the
  folder), through the workspace's access scope. It is a plain mapping, with no model, when the input
  is already structured (a Shopify order), and a step when the input is messy (an email).

### A panel is a folder

- A panel is a small folder of declarations: its types, steps, views and sources.
  It lives in `.swim/panels/<name>/`.
- The declarations are data, not Python. Swim builds the types and the steps from them, so installing
  a shared panel does not run a stranger's code inside Swim. The code a panel does carry
  (a custom view, a source's command) is declared, and approved at install.
- Installing a panel is adding that folder; sharing one is sharing it. No registry yet.
- The data is not in the panel's folder. Removing a panel leaves its records, and another panel
  for the same job picks them up.
- Because the data is shared, panels build on each other: the owner's own sales dashboard is a view
  over the orders an installed Shopify tracker brought in, and a cold-email panel works on the CRM's people.

### Rules that keep multiplayer possible

- One gate: every write goes through one Swim API as a small change ("set this field"),
  never from a panel's code straight to disk. The gate checks each write against the record's type.
- An author: every write carries who made it: the owner, an agent, a source, later another person.
- No private state: a panel keeps none of its own. The shared definition (types, views) is separate
  from each person's preferences (my filter, my sort).
- Permissions, history, live updates and conflict handling then live in Swim once,
  and every panel inherits them.

### Agents and records

- A thread's work on the folder waits for a merge. Records do not: they are the live state of the project.
- An agent's writes to records apply at once. "Add Marie to the CRM" shows her in the CRM right away,
  not after the thread is merged.
- Risky writes (deleting many records, anything sent outside) go through approvals first.
- A write that does not fit the type is refused, with the reason, so the agent can correct it.

### Open

- Changes to a panel's definition (its types, steps and views). Proposed: unlike records, they wait for the merge.
- The file format in which a panel declares its types and steps.
- The exact core types and their fields. Too rigid and panels fight them; too loose and nothing is compatible.
- Where a workspace's panels sit in the navigation. Needs a design pass.

## Working design hypothesis

Agreed as the direction, to keep this one product and not four. The details are still to be designed.

- One conversation object: the thread. An AI conversation, an email and a WhatsApp message are threads.
- One data object: the record. A bug, a candidate and a contact are records. A thread is a record too.
- A panel is a set of contracts over records (its types and steps) and the views generated from them,
  not a separate app.

## Typed data and DSPy

Concept: [Steps](CONCEPTS.md#steps).

- A panel is typed data: strict contracts for its records and its steps, from which the views are
  generated (see Panels).
- The contract is defined once, as one Pydantic model per type. Two things hold everyone to it:
  - the write gate checks every write, whoever makes it: the owner in a view, a source, an agent in a thread;
  - DSPy holds models to it: each step is a DSPy signature whose inputs and outputs are those types.
- DSPy is the layer for every step where a model has to return typed data:
  dispatching a message to a workspace, turning a discussion into tasks, filling a panel's records.
- DSPy guards model steps only. Everything else is held to the contract by the gate.
- Rendering a view from typed data is plain code, not a model call.
- Each correction the owner makes to a field that a step filled in is a labelled example.
  DSPy can use these to measure and improve the step, so a panel gets better with use.

What a contract says, written as Python for reading (a panel declares the same thing as data):

```python
class Deal(Record):
    company: Ref[Company]
    stage: Literal["lead", "talking", "won", "lost"]
    amount: float | None

class ExtractLead(dspy.Signature):
    """Find the person and the deal in an incoming email."""
    email: Message = dspy.InputField()
    person: Person = dspy.OutputField()
    deal: Deal | None = dspy.OutputField()
```

- DSPy is a new and heavy dependency; before it, Swim depends only on FastAPI and uvicorn.
  It is loaded when a step runs, never when Swim starts.
- DSPy calls models through an API, while agents run on subscription tokens. So a step's model call
  goes through Claude Code itself: one run with every tool off, paid the way the workspace's agents
  are (`swim/steps.py`). Proven on one step, discussion → list of tasks: one call, 5 to 11 seconds.
- DSPy ships a Claude Code model of its own. Swim does not use it: it takes the login Claude Code
  saved and calls the API directly in Claude Code's name.
- One step is wired into the product: thread → history entry, when a thread is archived
  (`swim/history.py`). Run once against Claude Code, on a short thread: one call, 8 seconds.
- Not built or tried yet: a step writing through the gate, examples and
  DSPy's optimisers, Codex, and steps on a remote VM.

## Build order

1. Design: clickable mockup with fake data.
2. Workspaces, threads with tasks, knowledge base, principles, remote agent that keeps running.
3. Email / WhatsApp ingestion and dispatch.
4. Panels beyond home, in this order: one DSPy step proven on subscription tokens (done); the record store,
   its types and its write gate (done for tasks); three views (table, board, detail); a tasks panel, then a CRM as the
   first test of shared types; sources; custom views.

## Look and feel

- Refined, elegant, minimal, with a lot of white space. Reference: Superhuman.
- Switchable dark and light modes.
- Every workspace except Zero has a colour, and that colour permeates the interface:
  the whites and blacks carry a little of it, and highlights are full of it. Zero stays neutral.
- Workspaces are numbered: 00 Zero, 01, 02, 03 and so on.
- Layout: a top navigation bar (Inbox, Knowledge, Principles, Resources, Agents) and a left workspace bar,
  always collapsed to show only each workspace's number and colour; hovering it shows the names.
  Both sit in a thin, slightly rounded, transparent frame.
- In a thread, an optional list of the workspace's threads sits on the left and pushes the thread
  (and the chat below it) to the right.
- The colour is monochrome per workspace: text, greys, lines and backgrounds are all in the workspace hue.
- Fonts: Kode Mono for the numbers, IBM Plex Sans for text (IBM Plex Sans Condensed as the narrow cut),
  IBM Plex Mono for code.
- Colour bank for workspaces: #C2F970, #F72585, #FBFF12, #2EC4B6, #6FFFE9, #F6AE2D, #B9FAF8, #7209B7, #4F772D, #F95738.
- Each bank colour generates its own palette: a ramp that starts on the colour, loses saturation and
  brightness, passes through a near-grey and ends on a dark tone of roughly the opposite hue.
  The interface of a workspace is built from that ramp. Filled highlights use the exact bank colour.

## 2% unhinged

Swim is a serious tool, and 2% unhinged. Easter eggs hide around it, for the owner to find, and never
cost the owner a click or slow the serious 98%.

- Voice chat asks for a fruit name as the confirmation key ("say a fruit to send it"). Etc.
- Left alone for two minutes (no key, no mouse in the window), the screen turns into a primordial soup:
  Conway's Game of Life over the whole window. Any activity fades it away: first the soup's background,
  then the cells. The waking key or click does nothing else. Time under the soup is not screen time. (`web/soup.js`)
- Both soups count the classic shapes at the bottom: blocks, beehives, loaves, boats, ships, tubs, ponds,
  blinkers, toads, beacons, gliders. A shape counts once nothing else lives within two cells of it.
- Double-clicking the Swim wordmark opens a Life board: paint cells, Space runs or pauses the generations,
  Left goes back one generation, Right speeds up, Down clears the board, Escape closes it. (`web/soup.js`)
