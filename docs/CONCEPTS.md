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

Three of its **parts** can be switched off in its Preferences: Knowledge, Agents (the specialists beside Main) and
Principles. Knowledge has its tab on the bar; Principles and the specialists are tabs of Preferences. Each is on until
you switch it off (`off` in its `workspace.json`). Off, its tab (or its part of Preferences) is hidden and its agents'
prompt leaves it out; nothing on disk is deleted, so switching it on again brings it all back. Zero keeps all three.

*Example: `swim add ~/code/kestrel --name Kestrel`. Main reads the README, writes what it learned to the knowledge
base, and sets one "Launch" button that starts the whole project.*

Code: `swim/store.py`, `swim/setup.py`.

## Zero

<p align="center"><img src="images/overview.svg" alt="Mail, calls, messages and your own requests go through Zero to one workspace per project" width="760"></p>

**The workspace for everything else, and the one that sees all the others.** Zero is always there, numbered 00. It
handles what belongs to no project (your mail that no workspace takes, your calls, your day), reads every other
workspace, and starts threads in them. It routes work; it does not do a project's work itself.

**Projects.** A workspace is a hard perimeter: its own access, its own mail and calls, its own number on the rail. Work
that needs none of that (a side of a business, a code project, an idea you come back to months later) is a **project**
inside a workspace, Zero or any other: the same folder with the same `.swim/` (threads, knowledge, history, its own
agent), listed on that workspace's home, with no number on the rail and no settings of its own. While it is in a
workspace its agents reach what that workspace reaches (accounts, People, keys) and run with its preferences. It has no
inbox: the mail stays the workspace's. A project **graduates** to a workspace, and a workspace becomes a project of
another, in a click from its Preferences → Danger zone: one line of its `workspace.json` changes (`under`), nothing moves.

*Example: from the quick bar (Option+Space) you say "the Kestrel pricing page has a typo in the Pro tier". Zero starts
a thread in Kestrel; Kestrel's own agent fixes it on its own branch; you follow it from Zero or from Kestrel.*

Code: `web/across.js`, `swim/quick.py`, `swim/briefing.py`.

## Thread

<p align="center"><img src="images/threads.svg" alt="Threads branch off main, each merged by its agent when its tests pass" width="760"></p>

**A conversation with an agent, and a branch of work.** You talk to agents the way you write to people: one thread
per subject. When the workspace's folder is a git repo, each thread works in its own copy of the folder (a git
worktree, `.swim/worktrees/<thread>/`) on its own branch, `swim/<thread>`. Ten threads can work at once without
touching each other, and the folder changes only when a thread is **merged**: by its agent once the work is done
and checked, or by your click. A thread can split into **sub-threads**, each on a branch started from its parent's
work and merged back into it. Sub-threads that finish together merge one at a time, and never while the parent's
agent is in a turn: theirs waits for it to end. When a sub-thread clashes with its parent, its agent resolves the
conflict on its own branch, without asking; a conflict with the folder is still put to you.

A thread that has reached its goal is **archived**, which writes its entry in the workspace's history.

An agent **carries on** by itself. A turn ends when the agent replies; when it ends with steps of the thread's plan
still to do and no card for you, Swim starts the next turn, with no model deciding it: the plan and the cards are data
it already holds. A step that is blocked waits for you without holding the others, and a check that failed is sent
back to be fixed once before you are asked. It stops at a card for you, at your own message (which always comes first),
when a turn of its own finished no step or ticked one with no check to show for it, and after ten turns in a row (a
preference; zero switches it off). A thread stopped that way is **stalled**: it waits for you and says why, never as
if it were done. These turns take their place in the line of automated turns and respect your share of the subscription.

*Example: "Write the five pages of the plan, don't wait for my go." The agent publishes page 2 and reports; Swim sends
it on to page 3, 4 and 5, each with its report and its commit. The redirect only you can set in Cloudflare stays in
For you the whole time. After page 5 nothing is left that it can do, and it stops.*

A thread where only agents talk is a **background thread**: one an agent starts (a sub-thread, or a specialist briefed
for a piece of work), or one the clock opens for an agent's own event. What an agent posts there, or in the thread that
started it (a **report** to its parent), is signed with its name, never as yours, and the other thread's agent takes a
turn on it without calling you. A background thread stays out of your lists, the rail's counts and focus; it shows under
its parent, on its agent's page and in a search. The moment it needs you (a card, something blocked, an error, an
approval) it shows like any thread, and goes back once you answered. An agent asked to keep a thread in view starts it
with `"background": false`.

*Example: Main starts a weekly subscription check with a specialist, under its own thread. Each Sunday the check reports
to Main in a few lines, and nothing reaches you; the week a renewal needs a yes, that thread appears in For you.*

*Example: "Add a dark mode to the settings page." The agent plans, edits, runs the tests on its branch, merges, and
suggests archiving. Meanwhile another thread in the same project is rewriting the onboarding.*

An **experiment** is a thread that is judged by a number (`!!experiment`). The agent's first turn proposes a command
that measures the work, and you start the loop once from its card. Swim takes the baseline, then after each turn runs
the command itself: a better number keeps the commit, anything else puts the branch back at the best commit. It ends
after its tries, or after five in a row with no gain; a card or a message of yours pauses it.

*Example: "!!experiment Bring the state refresh under 50 ms." The agent proposes `uv run python scripts/bench_state.py`,
lower is better, 72 now. You click Start. Over the evening, 14 tries: 5 kept, 9 reverted, best 41 ms. The card shows
each one.*

A **race** gives the same brief to several agents at once (`!!race opus sonnet codex …`, or `!!race 3 …`), each in a
background sub-thread on its own branch. Nothing starts before you say go ahead on a card that says what it may cost.
No entrant merges itself. When all of them are done, the card shows each branch's commits, lines, checks and cost
(and its best score, with `!!experiment`), and the one you pick is merged; the others are archived without merging.

Code: `swim/store.py`, `swim/agent.py`, `swim/onward.py`, `swim/branchoff.py`, `swim/experiment.py`, `swim/race.py`.


## Agent

**An AI agent, run on your own subscription.** Claude Code or Codex, running headless, picked per workspace (its
**runner**); the agent is one piece, so another can take its place. Codex is newer: Claude Code's own extras (writing a
reply again, compacting in place, a sub-thread copying the conversation, Swim's approvals) are not there on it. Each workspace has a **Main** agent, named after it
(Kestrel's is Kestrely). You can also hire **specialists**: an agent is a folder that grows (a brief, the
skills it uses, a cheatsheet it writes for itself, notes on your feedback), so it gets better at one kind of work the way a
freelancer does. A specialist can be general (hired in any workspace, keeping what it learns about a project in that
project) or belong to one workspace. Swim comes with six, in Zero, ready to hire: an SDR, a demand-generation
specialist (Demand Jenny), an asset producer, an accountant, a project manager and a defensive security specialist
(Warden). When something is urgent, a specialist books 30 minutes in your calendar to go through it with you: no call, no notification. A specialist writes to people only
back into a conversation its workspace's Inbox already let in, as a card you send; it never sends a mail or a message
itself, whatever the sliders say. Specialists share your subscription: a share of each window is kept for you
(Settings → Agents, 30 % by default), and while only that is left, the turns you did not ask for wait and start by
themselves later. Each one's page shows what it spent this week and the cards it left for you to send.

**The queue.** Every turn is a process on the machine Swim runs on. When that machine is short of memory or its processor is overloaded (a small
server) and an agent is already at work, a new turn is queued instead of started: your messages first, then the
oldest. It starts by itself once a turn ends or memory frees up, the thread says why it waits, and Start now starts it
anyway. A turn that started is never stopped. How much memory is kept free, and how busy is too busy, are yours to set (Settings → Agents).

*Example: five threads are at work on a server with 8 GB. You send a sixth message: its thread says "Queued", and its
agent starts a few minutes later, when one of the five is done.*

Agents keep working when you close the window or restart Swim. A **skills library** is in every agent's reach, and it
is the one place skills live: a specialist holds a list of the library's skills that are its own, shown first on every
turn as a menu it picks from before any piece of work (you call one with `/its-id` too), and it improves them where
they are, so the library is shaped by your feedback to every agent that uses it (each change kept, and undone from the
agent's page; the Library tab says which agents use each skill). Swim also comes with skills of its own that every agent
has in every workspace, ticked nowhere: how to draw a surface, and Avalanche, the open-source runtime an agent builds a
**workflow** with when you want one (a process that runs the same way each time: fixed steps, checks, approvals).
A project's own skills, kept where every coding agent looks (`.agents/skills/`), reach its agents too, whatever they run on.

**Lessons.** When your feedback changes how a specialist works (it edits its brief, its cheatsheet, its notes or a
skill; what it only noticed, in its scratchpad, is no lesson), that turn is a lesson: under its reply, "<name> learned:
<what it changed, and why>", the files, and Undo, which takes back all it changed in that turn. Its page lists them,
"What it learned", and the ones you have not seen yet are counted on the Agents tab of Preferences and on its row
there, background threads included. Main has no folder of its own: it proposes a **principle** instead, which you add
with a click.

**Two sliders say how far it goes by itself**, per workspace, in Preferences → Agents. **Tools** is what it does on
your computer without asking, in four notches: *Careful* (it edits files and asks for the rest), *Balanced* (routine
work passes; what is critical is asked, and what loses your own work here), *Broad* (it asks only what is critical: a
payment, deleting production data) and *Free* (it never asks). Deploying, installing, pushing or sending what you asked
for is never asked: your message is your go-ahead. **`!!go`** in a message lifts the rest for the turn it starts: only a
payment or deleting production data is still put to you (the terminal, the browser's final clicks and the build machine
included); a Go ahead on a confirm card does the same for the turn it starts. **H2H**, human to human, is what it does in your name toward people: *Off*, or *Drafts*: when
someone linked to the workspace in People waits for your reply to their email, the workspace's Main prepares it in a
thread as an email card, and you are told "Reply ready for Jane". You read it, change it and send it; nothing leaves
without your click. Two more notches are drawn and not built: sending what is routine, and answering by itself.

*Example: Jane, a client of Kestrel, answers on Saturday with two times that suit her. A minute after the mail is
fetched a thread opens in Kestrel, its agent reads the conversation and your calendar, and writes the reply with the
event beside it. Your Mac says "Reply ready for Jane"; you open it, change a word, send.*

Code: `swim/agent.py`, `swim/agents.py`, `swim/hire.py`, `swim/h2h.py`.


## Blocks

<p align="center"><img src="images/reply.svg" alt="A reply with a plan, a tradeoff and a Go ahead card, beside the projector" width="760"></p>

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
| `email`, `message` | A mail or a LinkedIn reply, edited in place, sent or drafted by you; a mail may carry files and show images in its text |
| `post` | A text for you to publish (a LinkedIn post, a tweet), edited in place and copied |
| `connect` | An outside service the agent needs, connected right there |
| `report`, `contribute` | A bug or an idea for Swim's makers, sent as an issue; a change to Swim made in its own workspace, opened as a pull request on its public repository. Both scrubbed of what looks private, both sent by your click |
| `event`, `person` | A meeting, a contact, added with a click |
| `product` | Something to buy, as a card: its price and how old that price is, the price per 100 g, 100 ml or unit worked out by Swim, rating, delivery, and Open and Add to cart in the workspace's browser (Amazon's add-to-cart address). Products of one group are compared, sorted and chosen from |
| `actions` | Every suggestion the agent makes (a new task, a task to mark done or merge, an event, a person to link, a principle to add or change when you corrected it in a way that should hold everywhere), each with its default as a button, Discuss and Skip |
| `svg`, `mindmap`, `chart` | Drawings in the conversation |
| `<a2ui>` surfaces | A small form or interface the agent builds for the moment ([A2UI](https://a2ui.org/)) |

One decision, one card: when a reply offers the same choice twice (a `questions` block and a `compare` table with the same options), Swim draws only the more specific card.

One reply, one answer: when a reply holds several decision cards (questions, a tradeoff, a plan to approve…), each answer waits until the others are given, then they all go to the agent as one message, so it never acts on half of them. **Send now** on a held answer sends early, and anything typed in the message box takes the held answers along.

You decide; the agent does the typing. When it suggests something, it proposes the default for you to click, never a chore to go and do. Nothing is sent, published or paid without your click.

Code: `swim/blocks.py`, `swim/cards.py`, `swim/compose.py`, `swim/surfaces.py`, `swim/reports.py`, `swim/contribute.py`, `web/blocks.js`.

## Projector

**The panel beside the conversation, where the work is shown.** An agent projects what it made: an image, an HTML
page, a table, a document (edited live), a video, or a site it started. The one or two pieces a thread is about (the
spec, the mockup) are pinned as **artefacts**. In the desktop window the projector also holds a real **browser**,
signed in as the workspace and with a page of its own for each thread, kept as you left it. Agents check the pages
they build there and, for services with no API, act for you (the **pilot**: the final click, Submit or Pay, is always yours).

Code: `swim/projector.py`, `web/projector.js`, `swim/pilot.py`, `desktop/`.

## Knowledge: pointers, not copies

<p align="center"><img src="images/knowledge.svg" alt="An index page pointing to passages of a call and a thread" width="760"></p>

**What a workspace knows, kept so it cannot go stale.** A source is dated and never changes: a recorded call, a
thread's messages, a mail, a document, a web page. Swim keeps no copy of what a source says, only that it says
something about a subject, and where. The **index** (`.swim/knowledge/index/<subject>.md`) is one page per subject,
each line a pointer to a passage:

```
- 2026-11-11 · call with Jane Park · pricing: free cap or paid tier → [turns 40-52](swim:call/<id>#40-52)
```

Agents read the passage before they cite it or decide on it. What is not a copy of a source (the vision, how the
project runs, research) stays a plain document in the knowledge base.

**Bookmarks** are the owner's pages and files, in `knowledge/bookmarks/`: the bookmark icon on a projector tab (shown on
hover, filled once saved) saves what the tab shows there as a pointer, one small file per address (its title, the
address, the day, who saved it, a note), never the page's text, and a line in `index/bookmarks.md`. For the browser it is
the page the owner is on now; for a file, `swim:doc/<ws>/<path>` or its path. The same address saved again updates its
one file and its one line. A bookmark picked in Knowledge opens its page or file in the projector.

**Its history.** Every change to the knowledge base and to the principles is kept with the thread it was made from:
what an agent edited during a turn is recorded when the turn ends, under that thread. The History button (on a file, on
Knowledge's first page, on the Principles tab) lists the changes, shows each one as a diff, and Undo takes one back
and nothing else, a removed file included. Only the owner undoes.

**Links.** Every Swim thing has an address of the same form (`swim:task/<workspace>/<id>`, `swim:person/<id>`, beside
the pointers above), and one lookup says what it links to and what links to it, one hop: a task → the call it came up in
→ the person on that call → their latest mail. The links are the ones the fields already hold (a task's parent, a
payment's invoice, an interaction's pointers, an index page's lines), plus `refs` on every record and person for the
rest. Search finds a thing; links make the next hop exact. The Backlog, People and the books show them as "Linked to"
and "Mentioned in". The grammar and the types of links are in [LINKS.md](LINKS.md).

Code: `swim/sources.py`, `swim/links.py`, `swim/bookmarks.py`, `swim/routes/knowledge.py`.

## History

**The project's changelog, written for you.** Archiving a thread writes one entry: what it decided, what it did, and what it
ruled out (a cause or an approach it checked and found wrong, so a later thread does not start there again).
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
| **Routine** | Swim itself | **Noctambulist**, each night: archive what is resolved, index the day's sources, tidy the backlog, learn from the friction of the last days across threads (tools refused, failed checks, stalls, errors, the owner's corrections: a principle or a lesson proposed, applied by the owner's click) |
| **Habit** | you, often on an agent's proposal | "Whenever a thread is merged, run the tests" |

Code: `swim/clock.py`, `swim/noctambulist.py`, `swim/habits.py`.

## Your day

**What you set out to do today, and where you stand.** Switched on in Settings, a morning box asks for the day's
goals, one a line, each tied to a task of a backlog and grouped under the week's goals. Every day starts fresh: what is
still open from earlier days is a list to pick from, one click each, never filled in for you. At :55 of each hour a
take-over shows only the goals, those that moved first, each with the threads that work on it, the agents' turns in them
today and what Swim found (task done, subtasks, mail sent), and asks where you are; in the evening a review reads the day
back and sends what is open on to the next day. A goal is an **action** (yours to do)
or a **waiting** item (on someone else: a line starting with `waiting` or `attente`, or one click on My day): a waiting
item leaves the day's count, goes on by itself from day to day, and after three days comes back once as a nudge in the
morning box ("Nudge Paul about the minutes"). **Freestyle today**, on the morning box or My day, keeps the screen to
you for the day. A Stats button opens how the days went: days complete, the share of goals done, goals done a day,
threads and agent turns a goal, what served each goal of the week, and a strip of the last 30 days. No streak.

*Example: "attente @Gabriel sign the minutes" leaves your list for a "Waiting on" section; three days later the morning
box offers "Relancer @Gabriel : sign the minutes", a two-minute action you tick.*

**Your list decides what Home shows.** While today has goals, a workspace's Home lists the threads that work toward one
of them, or toward a goal of the week, whatever their state, and the people who wait on your answer. A thread started
for anything else is a side quest: it is in Threads only, even when its agent asks you something. Swim links a new
thread to a goal by itself when it names it, and says so under the thread's title, where you change it in one click
(another goal, or "a side quest"). A day with no goals, or a freestyle one, has no list: Home then shows what waits on you.

*Example: this morning's list holds "#kestrel finish the contract". The thread you start in Kestrel about the contract's
clauses is on Kestrel's Home at once; the one you start in Harbor on a whim is not, and Harbor's Home stays quiet.*

Code: `swim/day.py`, `swim/goallink.py`, `web/day.js`, `web/daypeek.js`, `web/goallink.js`.

## Access

**What a workspace may reach outside, ticked per workspace.** An account (a mailbox, a calendar, a Slack) is connected
once, through [Composio](https://composio.dev), and is off in every workspace until you tick it there. The same goes
for MCP servers (Figma, Supabase…), command-line tools (`gh`, `railway`…) and keys. An agent never holds more than
its workspace was given, and your own logins on the computer are never its. Your own browsers too: a profile of Chrome, Firefox or
their kin, synced, lends its cookies to the browser of each workspace ticked for it, so a site you are signed in to there
is signed in to in Swim; they are read on your computer and never go to the server. Each profile keeps a jar of its own
in each workspace, beside the sign-ins you made in Swim: the browser shows one at a time, picked from the chip in its bar
(or by an agent that must act as one account), so two accounts of one site never mix.

**Approvals**: every tool has a preference (allow, ask, deny), set globally, per workspace, or for one thread. A call
that is critical (a payment, deleting production data) is always put to you, `!!go` or not.

Code: `swim/access.py`, `swim/composio.py`, `swim/catalog.py`, `swim/clis.py`, `swim/permissions.py`, `swim/gate.py`.

## Inbox: mail, calls and messages

<p align="center"><img src="images/inbox.svg" alt="Incoming items routed by filters to their workspace, the rest to Zero" width="760"></p>

**Everything that comes in, sorted into the workspace it is about.** Mailboxes (Gmail, Outlook), recorded calls and
LinkedIn messages are read once and **routed**: a project sees only the mail something lets in (a contact of the
project, a conversation you wrote in, a filter). **Zero** takes the rest.

**Zero is the mailman, and reads each mail once.** Every new conversation is read by one step, on a small model, that
follows the **mail manifest**: one page of Zero's knowledge base (`mail-manifest.md`) that you read and edit. It says
the kinds of mail (person, lead, cold, newsletter, transactional, notification), what each workspace takes and does
not, the priority panels, and the lessons you taught. The read says each conversation's kind, the workspaces it belongs
to and its panel, with why in a line. Python has the last word: someone in People, or at a domain someone in People
writes from (webmails aside), or a conversation you wrote in, is never cold; cold mail and newsletters never go to a
project, even when they name it, and stay in Zero. A mailbox several workspaces read is sorted between them by your
rules first (each workspace's IN filters: plain conditions, applied by Python), then by contacts, then by that read.
Your Right or Fix on a conversation wins, and is a lesson added to the manifest; so is a move to another panel. No rule
is learned: the manifest is what Zero knows. Its page says why it is in each workspace (a rule, Zero's reason, a
contact, you) and Fix is one click: a chip per workspace, toggled. Every rule is listed in Zero's Preferences → Mail &
calls, to edit (tested on the mail held), switch off or remove. A domain whose people should not vouch for its mail is
taken out of People in one click, from a person's page. Zero's own OUT filters stay yours: proposed from Filter out,
kept with your click.

**Chats** (LinkedIn messages, WhatsApp) are not routed by rules: one conversation with someone runs for years, about
several projects and your own life. A step reads each new message with what each workspace is about and places it in
the projects it concerns, or in none. A project sees only its **span**, the messages placed in it, never the whole
conversation; Zero sees it all. Your Right or Fix on the latest exchange wins, and no filter is learned from a chat.

Code: `swim/mail.py`, `swim/mailread.py`, `swim/routing.py`, `swim/mailrules.py`, `swim/chats.py`, `swim/calls.py`, `swim/sessions.py`.

**Mail by priority.** Within a workspace, what shows is put in panels by what it asks of you now, not by the mailbox's
tabs: Urgent & important, Urgent, Important, Delegate, Information, Invoices, and Other (older mail, or mail not sorted
yet). Zero's one read of each conversation gives its panel, with your goals of the week and of the day and the open
tasks in mind, each with why in a line; an urgent one is read again after two days, since urgency passes. You move a
conversation with one click, a few words if you like: your move stays, and is a lesson in the mail manifest, folded
into fewer as they grow. The rail counts what is unread in the first four.

Code: `swim/mailprio.py`, `swim/mailread.py`.

**The solicitation policy: what strangers sell you, fended off.** Each workspace keeps a few "looking for" lines
("a great marketing agency", "new running shoes"), each ending on a day or with a backlog task if you like. Once you
turn the policy on for a mailbox, Swim sorts each stranger who writes (nobody in People, never written to, no reply of
yours) once: receipts and people who want what you offer are never touched; mail that answers a line is let in where
the line is; a newsletter nobody asked for is unsubscribed by its one-click link (after a two-week trial where it is
only listed); a cold email is marked as spam, never deleted, and only when the mailbox's own contacts say it is a
stranger. Anything not sure is asked. Everything done is logged with Undo or Keep. It is the one place Swim itself
organizes your mailbox; agents still never do.

Code: `swim/solicit.py`.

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
