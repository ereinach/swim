<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="design/logo/swim-dark.gif"><img src="design/logo/swim.gif" alt="Swim" height="100"></picture></p>

<h3 align="center">An agentic suite to manage different projects and businesses with calm and clarity.</h3>

<p align="center">
Swim is an open-source home base for people who juggle several projects at once. Each project gets its own agents,<br>
its own memory and its own inbox, and they all live together in one calm window on your own computer.
</p>

<p align="center">
<a href="https://github.com/ereinach/swim/actions/workflows/tests.yml"><img src="https://github.com/ereinach/swim/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
<img src="https://img.shields.io/badge/runs-on%20your%20machine-informational" alt="Runs on your machine">
</p>

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/thread-dark.png"><img src="docs/images/thread-light.png" alt="A thread in Swim: the agent's reply holds its checks and a tradeoff to decide; the projector beside it shows the page it built" width="880"></picture></p>

---

## The problem: you are the glue

If you run more than one thing (a product, a couple of clients, the company's paperwork, that side project you keep
promising yourself), you know the feeling. Every project has its own repo or folder, its own email threads, its own
people and its own half-finished tasks, and none of your tools see the whole picture.

Your chat assistant forgets everything the moment you open a new conversation. Your coding agent is brilliant, but it
only ever sees the one repo you opened it in. Your task tracker remembers everything and does none of it. So the real
integration layer is you: pasting context from one window into another, remembering who said what on which call, and
chasing the things that quietly got stuck.

**Swim takes that job off your hands.** It gives every project a place to live, puts agents to work in each one, and
brings you only the decisions that actually need you.

| | Chat assistant | Coding agent | Task tracker | **Swim** |
|---|:---:|:---:|:---:|:---:|
| Remembers each project, and where each fact came from | – | – | ✓ | **✓** |
| Actually does the work, not just talks about it | – | ✓ | – | **✓** |
| Runs many pieces of work side by side, safely | – | – | – | **✓** |
| Sorts your mail, calls and messages by project | – | – | – | **✓** |
| Keeps working while you're away | – | – | – | **✓** |
| Waits for your click before anything leaves your computer | – | – | – | **✓** |

## Every project gets a home

Point Swim at a folder and it becomes a **workspace**. It can be a code repo, a client's shared documents, or an empty
folder for an idea you had this morning. The workspace's agent reads what's there, works out how the project runs, and
sets up a single button that starts the whole thing. From that moment on, the project has a memory of its own: what
it knows, what was decided, who's involved and what's still to do.

Above all your workspaces sits **Zero**, your personal home base. Zero can see every project at once, so you can ask it
"what happened overnight?" and get one answer that covers them all. When you ask it for something that belongs to a
project, it doesn't try to do the work itself: it hands it to that project's agent, which already has the context.

<p align="center"><img src="docs/images/overview.svg" alt="Mail, calls, messages and your own requests go through Zero to one workspace per project" width="880"></p>

## One workspace, the whole context

The idea behind Swim is simple: an agent does good work when it has the whole context, and the context of a project is
scattered across your mail, your calls, your tools and your head. So Swim gathers all three around the workspace.

- **The messages.** Mail, LinkedIn messages and recorded calls are routed to the workspace they're about.
- **The tools.** Each workspace is given its own accounts, MCP servers, command-line tools and keys, and its agents
  reach nothing else.
- **The rules.** Each workspace has its principles, the way you want work done there, which every one of its agents
  follows.

On top of that, a workspace keeps small stores its agents read as they need them, rather than everything stuffed into
every prompt. **Knowledge**, **People** and **History** hold references: each line says what a call, a thread, a mail or
a document was about and points to the passage itself, so an agent can go and read the source. The **Backlog**, the
**Calendar** and **Administration** (invoices, payments, tax filings) are panels you switch on when a project needs
them; their records link to the threads, tasks and documents they came from.

## Ten agents at once, and none of them in each other's way

You work with agents the way you'd work with colleagues: you start a **thread** for each subject and write what you
want in plain words. Behind the scenes, every thread gets its own git branch and its own copy of the folder, so you
can have one agent adding Google sign-in while another rewrites the onboarding and a third investigates a bug, without
any of them stepping on the others' files.

When an agent finishes and its tests pass, it merges its work on its own. When it hits a question only you can answer,
it stops and asks, with the options already laid out for you.

<p align="center"><img src="docs/images/threads.svg" alt="Three threads branch off main: one merged after its tests passed, one waits for your decision, one still writing" width="880"></p>

## You make the decisions, the agents do the typing

Agents in Swim don't hand you walls of text to read through. Their replies come with **cards** you can answer in a
single click: a plan to approve, a question with its options, an email that's ready to send, or a **tradeoff** that
spells out not just the pros and cons of each choice but what each one would commit you to for good.

Anything that leaves your computer, whether it's a deploy, a payment, a `git push` or an email, waits behind a
**Go ahead** button that only you can press. And right beside the conversation, the **projector** shows you the actual
work rather than a description of it: the page running in a real browser, the mockup, the spreadsheet, or the document
you're editing together.

## Your inbox, finally sorted by project

Mail, recorded calls and LinkedIn messages arrive in the workspace they're about, where that project's agent already
knows the background and can draft a reply for you. The sorting is done by plain, readable filters that Swim tests
against your own mail before using them, and they learn from you every time you say "right" or "fix". A model only
steps in for the genuinely ambiguous cases. Anything that doesn't belong to a project lands in Zero, so nothing ever
slips through the cracks.

<p align="center"><img src="docs/images/inbox.svg" alt="Four incoming items routed by filters to Lambi, Kestrel, Books, and Zero for the rest" width="880"></p>

## A memory that can't drift from the truth

Most AI memory is a summary of a summary, and it slowly drifts away from what was actually said. Swim does it
differently: instead of copying facts, it keeps **pointers** to them. Its knowledge base records which passage of which
call, thread or email talks about each subject, and agents go back and read that passage before they rely on it.

Every night, while you sleep, a pass called **Noctiluca** goes through the day: it files new calls and decisions under
the right subjects, archives the threads that are done and tidies the backlog, so tomorrow's agents start exactly
where you left off.

<p align="center"><img src="docs/images/knowledge.svg" alt="An index page on pricing points to a passage of a recorded call and to messages of a thread" width="880"></p>

## And there's more

- **Specialists who get better with you.** Hire an agent for one kind of job, like a bookkeeper or a copy editor. It
  keeps its own skills and notes on your feedback, so it gets better at that job the more you work together.
- **Work that carries on without you.** Agents keep going after you close the window. You can schedule them ("on
  Thursday, check whether the client replied") or give them habits ("after every merge, run the tests").
- **Talk to it however you like.** Press Option+Space from any app to ask Zero something, have a spoken conversation
  with a thread in voice mode, or pick up any project from the phone app.
- **The paperwork, too.** An Administration panel keeps track of invoices, payments and tax filings. A model reads
  your receipts, but every sum is done by plain code, so the numbers add up.
- **Your machine, your keys.** Swim runs on your own computer, with your own accounts and subscriptions, and each
  workspace can only use the accounts you've ticked for it.

## See it

Every screenshot here is of a made-up world (four small projects, invented people), never of anyone's real data.
`scripts/screenshots.py` builds it and takes them again.

<table>
<tr>
<td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/inbox-dark.png"><img src="docs/images/inbox-light.png" alt="Zero's Home: mail, WhatsApp and LinkedIn in one list, what needs you first" width="100%"></picture><br><b>One inbox.</b> Mail, WhatsApp and LinkedIn together, what needs you first.</td>
<td width="50%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png"><img src="docs/images/dashboard-light.png" alt="Zero's dashboard: a Game of Life board of the week, one row per project" width="100%"></picture><br><b>Your week, per project.</b> Where your time went, and the agents'.</td>
</tr>
<tr>
<td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/calendar-dark.png"><img src="docs/images/calendar-light.png" alt="The calendar: the week's events of every project, and the tasks due" width="100%"></picture><br><b>One calendar.</b> Your events, your agents' follow-ups, what is due.</td>
<td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/people-dark.png"><img src="docs/images/people-light.png" alt="A person's page: what we know about them, and the timeline of exchanges" width="100%"></picture><br><b>People.</b> What you know about someone, and every exchange, across projects.</td>
</tr>
<tr>
<td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/knowledge-dark.png"><img src="docs/images/knowledge-light.png" alt="Knowledge: an index page pointing to the passages of calls and threads" width="100%"></picture><br><b>Knowledge.</b> Index pages that point to the source, never a copy of it.</td>
<td align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-dark.png"><img src="docs/images/phone-light.png" alt="The phone app: a thread with the agent's questions to answer with a tap" width="60%"></picture><br><b>On your phone.</b> Read, answer, tap a card.</td>
</tr>
</table>

## A day with Swim

1. **8:00.** You press Option+Space and ask "what happened overnight?" Zero tells you that two threads finished, one
   is waiting for your decision and an invoice is now late.
2. **8:05.** The waiting thread asks whether the new signup should offer Google sign-in only, or passwords too. You
   pick one with a click, and the agent carries on.
3. **10:30.** A client emails. The message shows up in that client's workspace, where the agent has already drafted a
   reply. You change one line and hit Send.
4. **14:00.** On your phone, you mention that the pricing page has a typo in the Pro tier. Zero starts a thread in the
   right project, and that project's agent fixes it on a branch, runs the tests and merges.
5. **Overnight.** Noctiluca files the day's calls and decisions under their subjects, so tomorrow's agents know
   everything you learned today.

**Agents run on Claude Code or Codex, with your own subscription.** No API bill per token, and no new account. Claude
Code is the one Swim grew up on; Codex is newer, and a few of Claude Code's extras are not there yet.

> **Status: early, and used every day.** Swim is built by one person to run all of their own projects, and it's built
> from inside itself: most of its code was written by agents working in Swim threads. You should expect some rough
> edges, frequent changes and no stable API just yet. It runs on macOS and Linux.

Curious how it all fits together? **[docs/CONCEPTS.md](docs/CONCEPTS.md)** walks through the building blocks one by
one, and **[docs/VISION.md](docs/VISION.md)** explains where Swim is heading and why.

## Get started

You need:

- [Claude Code](https://claude.com/claude-code) (`claude`) or [Codex](https://developers.openai.com/codex/) (`codex`),
  installed and signed in. Agents run on your subscription; pick which in Preferences → Agents.
- [uv](https://docs.astral.sh/uv/) (it brings Python 3.11+ for you).
- git.
- Optional: [Node.js](https://nodejs.org) 20+, for the desktop window.

```bash
git clone https://github.com/ereinach/swim.git
cd swim
uv run swim
```

Then open http://127.0.0.1:4747. On the first run, Swim creates two workspaces for you: **Zero**, your home base
(kept in `~/.swim/zero`), and **Swim** itself, pointing at this repository, so you can improve Swim from inside Swim.

To add one of your own projects, run:

```bash
uv run swim add ~/code/kestrel --name Kestrel
```

or paste the folder's path in Settings and click "Make a workspace from this".

### Optional: workflows with Avalanche

To have your agents build workflows (a process that runs the same way each time: fixed steps, checks, approvals, agent
steps inside them) with [Avalanche](https://github.com/avalanche-run/avalanche), an open-source Python runtime, install
its skill once:

```bash
uv run swim install avalanche
```

Every agent gets it from its next turn, and it is kept up to date daily. Without it, an agent asked for a workflow
offers this command.

### The desktop window

Swim works in any browser, but the desktop window gives you more: a real browser inside the projector (with its own
profile, so you sign in to a site once and it stays signed in), the quick bar from any app, and windows spread across
several screens.

```bash
npm install --prefix desktop     # once
uv run swim app
```

If Swim is already running, the window simply connects to it; otherwise it starts Swim for you.

### Connecting your accounts

Mail, calendars and other apps are connected through [Composio](https://composio.dev). Paste your Composio key in
Settings → Apps, connect each account once, then tick it in every workspace that's allowed to use it. Voice mode needs
a `GEMINI_API_KEY`, which goes in Settings → Keys. None of this is required, though: Swim is useful with nothing but
your agent's command-line tool.

## What Swim writes, and where

Swim is careful with your files. In a workspace folder, it only ever writes inside a `.swim/` subfolder, plus one
git branch per thread (`swim/<thread id>`) when the folder is a repo, and it never commits to your own branches.

```
~/.swim/                     Swim's settings, and Zero's workspace
<your folder>/.swim/
  workspace.json             name, colour, panels, what it may access
  doctrine.md                the principles every agent of this workspace follows
  knowledge/                 the knowledge base: documents, and the index of pointers
  threads/                   one file per thread
  records/                   tasks, events, habits, filters… one JSON file each
  history/                   what each archived thread decided and did
  worktrees/                 each thread's copy of the folder
  runs/                      caches and logs (never committed)
```

Delete `.swim/` and the workspace is gone; move the folder and the workspace moves with it.

## Docs

| | |
|---|---|
| [CONCEPTS.md](docs/CONCEPTS.md) | The primitives: workspace, thread, agent, blocks, projector, knowledge, records… |
| [VISION.md](docs/VISION.md) | Where Swim is going, and why |
| [CALENDAR.md](docs/CALENDAR.md), [ROUTINES.md](docs/ROUTINES.md), [HABITS.md](docs/HABITS.md) | What happens on its own: events, routines, habits |
| [VOICE.md](docs/VOICE.md) | Talking with a thread out loud |
| [COMMANDK.md](docs/COMMANDK.md) | The quick bar |
| [CLAUDE.md](CLAUDE.md) | The map of the code, written for the agents that work on it (and useful to humans) |

## Develop

```bash
uv run pytest
```

There's no build step anywhere. The web app (`swim/web/`) is plain HTML, CSS and JavaScript, so you edit a file and
reload the page; with `uv run swim serve --dev` (or `swim app --dev`) it even reloads by itself. Backend changes take
effect after "Restart Swim" in Settings, and changes to the desktop window (`desktop/`, plain JavaScript run by
Electron) show up the next time you open it.

The nicest way to work on Swim is from inside Swim, in the workspace it creates for itself on the first run.
[CONTRIBUTING.md](CONTRIBUTING.md) has the details.

### Vendored code

`swim/web/vendor/` holds code copied from npm, committed so running Swim needs no Node:

- xterm.js (`@xterm/xterm` 5.5.0, `@xterm/addon-fit` 0.10.0), the terminal on screen.
- `a2ui.js`, the renderer of [A2UI](https://a2ui.org/) (`@a2ui/lit` and `@a2ui/web_core`, 0.17.1 and 0.18.0, and what they need,
  in one file; licences in `LICENSE-a2ui`), which draws the interfaces an agent writes in a reply. To upgrade it,
  change the versions in `web-build/package.json`, then:

  ```sh
  npm install --prefix web-build
  npm run build --prefix web-build
  ```

### Formerly Swarmy <!-- legacy-name -->

Swim was called Swarmy. An install made under the old name moves to the new names by itself at its first start <!-- legacy-name -->
(`swim/legacy.py`).

## License

Swim is [MIT licensed](LICENSE): use it, change it and host it for anything you like. It runs on your own machine,
with your own accounts and your own keys.
