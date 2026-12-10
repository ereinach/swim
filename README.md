<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="design/logo/swim-dark.svg"><img src="design/logo/swim.svg" alt="Swim" height="72"></picture></p>

<p align="center"><b>Run all your projects with agents, from one place.</b><br>
A local, open-source workspace where Claude Code agents work in parallel on your projects, and you only make the calls.</p>

---

You have five projects, not one. A product, a client, the books, a side idea, your inbox. Each has its own repo or
folder, its own mail, its own people, its own half-finished tasks. A chat assistant forgets all of it between
conversations. A coding agent sees one repo at a time. A tracker holds tasks but does none of them.

**Swim is the place where all of it lives, and where agents do the work.**

- **One workspace per project.** Point Swim at a folder. Its agent reads the project, learns how it runs, and from then
  on knows it: its knowledge, its history, its people, its backlog.
- **Talk to agents the way you write to people.** One thread per subject. Each thread is an agent on its own git branch,
  so ten of them can work at once without stepping on each other. When the work is done and the tests pass, it merges.
- **You decide, the agent types.** Replies come with cards: a plan to approve, questions with options, a tradeoff that
  says what each choice commits you to, an email to send, a Go ahead before anything leaves your computer.
- **See the work, not a description of it.** The projector beside each conversation shows what the agent made: the
  page, the mockup, the table, the site running in a real browser.
- **It keeps going without you.** Agents keep working when you close the window. Each night, Swim *dreams*: it archives
  what is resolved, indexes what came in, and tidies the backlog. Events wake agents up ("Thursday, check whether the
  client answered"); habits react ("after every merge, run the tests").
- **Your inbox, sorted by project.** Mail, recorded calls and LinkedIn messages land in the workspace they are about.
  Everything else goes to **Zero**, the workspace that sees all the others and starts work in them.
- **Your machine, your subscription, your keys.** Swim runs locally (or on your own always-on box), on your Claude
  subscription. Each workspace reaches only the accounts you tick for it.

```
 Zero ── sees every workspace, routes work to them
  ├── 01 Kestrel   (your product)    threads · agents · knowledge · backlog · mail
  ├── 02 Lambi     (a client)        threads · agents · knowledge · backlog · mail
  └── 03 Books     (your company)    invoices · payments · tax filings
```

The ideas behind it are in **[docs/CONCEPTS.md](docs/CONCEPTS.md)** (start there) and where it is going in
**[docs/VISION.md](docs/VISION.md)**.

> **Status: early, and used every day.** Swim is built by one person for running their own projects, and it is built
> from inside itself: most of its code was written by agents in Swim threads. Expect rough edges, fast changes, and no
> stable API yet. macOS and Linux.

## A day with Swim

1. Morning: Option+Space, "what happened overnight?" Zero answers from every workspace: two threads finished, one waits
   for your decision, an invoice is late.
2. You open the waiting thread. The agent shows a tradeoff block: two ways to store the data, and what each commits
   you to. You pick one. It carries on.
3. In Kestrel you write "the signup form should accept Google sign-in". The agent plans, builds on its branch, opens the
   page in the projector, runs the tests, and merges. You glance at the screenshot.
4. A client's mail comes in. It shows up in that client's workspace, not in a pile. The agent drafts the answer as a
   card; you edit a line and click Send.
5. At night, Dream files the day's calls and decisions into the knowledge base, so tomorrow's agents know what you
   know.

## Get started

You need:

- [Claude Code](https://claude.com/claude-code), installed and signed in (`claude`). Agents run on your subscription.
- [uv](https://docs.astral.sh/uv/) (it brings Python 3.11+ for you).
- git.
- Optional: [Node.js](https://nodejs.org) 20+, for the desktop window.

```bash
git clone https://github.com/ereinach/swim.git
cd swim
uv run swim
```

Open http://127.0.0.1:4747. On the first run Swim makes two workspaces: **Zero** (in `~/.swim/zero`) and **Swim**
(this repository, so you can improve Swim from inside Swim).

Add a project:

```bash
uv run swim add ~/code/kestrel --name Kestrel
```

or, in Settings, give a folder path and click "Make a workspace from this".

### The desktop window

The desktop window adds a real browser to the projector (with its own profile: sign in once and it stays signed in),
the quick bar from any app, and windows across several screens.

```bash
npm install --prefix desktop     # once
uv run swim app
```

It attaches to Swim if it is already running and starts it otherwise.

### On an always-on machine

Run Swim on a home server or a small VPS and reach it from your laptop and phone over [Tailscale](https://tailscale.com),
so agents keep working while your laptop sleeps: [docs/HOSTING.md](docs/HOSTING.md).

### Connecting your accounts

Mail, calendars and other apps go through [Composio](https://composio.dev): paste your key in Settings → Apps, connect
an account once, and tick it in each workspace that may use it. Voice needs a `GEMINI_API_KEY` in Settings → Keys.
Nothing is required: Swim works with Claude Code alone.

## What Swim writes, and where

Swim only writes inside the `.swim/` folder of a workspace, plus one git branch per thread (`swim/<thread id>`) when
the folder is a repo. It never commits to your branches on its own.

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

Removing `.swim/` removes the workspace. Moving the folder moves it.

## Docs

| | |
|---|---|
| [CONCEPTS.md](docs/CONCEPTS.md) | The primitives: workspace, thread, agent, blocks, projector, knowledge, records… |
| [VISION.md](docs/VISION.md) | Where Swim is going, and why |
| [HOSTING.md](docs/HOSTING.md) | Running Swim on an always-on machine |
| [CALENDAR.md](docs/CALENDAR.md), [ROUTINES.md](docs/ROUTINES.md), [HABITS.md](docs/HABITS.md) | What happens on its own: events, routines, habits |
| [VOICE.md](docs/VOICE.md) | Talking with a thread out loud |
| [COMMANDK.md](docs/COMMANDK.md) | The quick bar |
| [CLAUDE.md](CLAUDE.md) | The map of the code, written for the agents that work on it (and useful to humans) |

## Develop

```bash
uv run pytest
```

There is no build step. The web app (`swim/web/`) is plain HTML, CSS and JavaScript: edit and reload the page.
`uv run swim serve --dev` (or `swim app --dev`) reloads it by itself when a file changes. Backend changes need
"Restart Swim" in Settings. The desktop window (`desktop/`) is plain JavaScript run by Electron as it is: a change
shows the next time the window opens.

The best way to work on Swim is from inside Swim: its own workspace is made on the first run.
See [CONTRIBUTING.md](CONTRIBUTING.md).

### Vendored code

`swim/web/vendor/` holds code copied from npm, committed so running Swim needs no Node:

- xterm.js (`@xterm/xterm` 5.5.0, `@xterm/addon-fit` 0.10.0), the terminal on screen.
- `a2ui.js`, the renderer of [A2UI](https://a2ui.org/) (`@a2ui/lit` and `@a2ui/web_core` 0.15.0 and what they need,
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

[MIT](LICENSE). Use it, change it, host it, for anything. Swim runs on your own machine, with your own accounts and keys.
