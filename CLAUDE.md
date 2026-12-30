# Swim

A local app from which one person runs all their projects with agents. The primitives (workspace, thread, agent,
blocks, projector, knowledge, records, steps…) are defined in `docs/CONCEPTS.md`; the product vision is in
`docs/VISION.md`; read both before changing behaviour. A new primitive, or one that changes, is written in
CONCEPTS.md too. The design reference is `design/Main.dc.html`.

## Layout

- `swim/store.py`: workspaces and threads as plain files in `<folder>/.swim/`. A thread marked `hidden` (as `quick`) shows in
  no list: the rail, the lists, the phone, the briefing, focus, tidy and the quick bar's find skip it. A page's refresh reads the same files and
  asks git the same questions again and again, so both are kept: `read_json` keeps what a file held until its stat changes and
  hands out a copy; `_asked` keeps git's answer until the repo's branches move (`_refs`). Read JSON through `read_json`, and
  put a git question a page asks at each refresh through `_asked`, when only the branches change its answer. What lists
  threads at each refresh (the rail, the thread list, the phone) reads `thread_heads`: each thread without its conversation,
  the last message cut short and `count`; `list_threads` gives them whole. `thread_heads` and `records.find` read a folder
  through `kept_folder`: kept while the folder keeps its stat (every write replaces a file whole, which dates its folder),
  each file's stat looked at every `FOLDER_GLANCE` seconds, made again only when one changed, one read of a folder at a time (the pages that ask meanwhile take what it made, `_FLIGHTS`); the server reads them all once as it starts (`server._warm`).
  What a turn says many times a second (`draft`, `activity`) is never written to the thread's file each time: `store.live`
  keeps it in memory, laid over the file by every read of the thread (`_lay`), and saved at the first word, at the thread's
  next save and every `LIVE_SAVE` seconds.
- `swim/agent.py`: runs a thread's agent headless and follows its event stream.
- Background threads (CONCEPTS.md, Thread): `background` on a thread an agent of the workspace started (routes/threads.py
  `_asker`, by the badge's thread, `request.state.thread`) or the clock opened (`clock._home`); `store.quiet` says it needs
  nothing of the owner, and then the rail's counts, focus and the phone's lists skip it, and the page lists it only under
  its parent (`bgQuiet`, `threadFamilies` in `web/inbox.js`, a "background" tag, `bgTag`) and on its agent's page
  (`background` on the agent's route). An agent's message, in a thread it starts or one it reports to, is signed with its
  name and `from_thread` (`_signed`), told to the receiving agent as such (`agent._from_agent`); a turn only such messages
  asked for leaves the thread unread as it was (`agent.sent_by_agents`). Agents are told in `agent.AGENTS_ONLY`.
- `swim/runners/`: what agents run on, one module per runner, one entry of `RUNNERS` each, picked per workspace (`runner`
  in workspace.json, else Zero's preference; Preferences → Agents). `claude.py` holds Claude Code's command line (its
  stream is read by `agent._tail`, the shape Swim was built on); `codex.py`, Codex's (`codex exec --json`, resumed by
  thread id, Swim's prompt as `developer_instructions`, its MCP servers as `-c` overrides, keys through the environment) and
  its events read into a neutral shape, followed by `agent._follow`. Claude Code's own features are its `FEATURES`;
  `agent.can` asks, and the others are refused with why (regenerate, compact) or skipped (fork, plugins, fast, approvals).
  A step (`steps.py`) runs on Codex when Claude Code is not installed. Codex is built to its docs; tests play recorded
  streams (`tests/fixtures/codex/`). Standard library only.
- `swim/pulse.py`: the pulse, how a page learns that something changed without asking every second. `store.write_json`
  announces every file Swim writes (`pulse.changed`, with its workspace and thread); the page listens on `GET /api/events`
  (server-sent events, `routes/pulse.py`) and refreshes then (`web/pulse.js`, which runs `tick` of `app.js`, one at a time). It says
  which threads changed: a thread on screen is read again only when it did, or something else in its workspace. What a running
  turn says as it goes (`pulse.live`, from `store.live`) is no change: it comes as `live` on the event, no kept answer is made
  again, and the page draws the thread on screen from what it holds with those fields (`pulseLive`, `thread(false, given)`). A conversation is
  drawn piece by piece (`piecesDraw` in `web/thread.js`): only the message that changed is replaced, never one the owner is typing in: it waits until they leave it (`piecesLeft`). A
  change made without `write_json` that a page must show at once calls `pulse.changed` itself; the rest (git touched from
  outside, a terminal ending by itself) shows at the page's full refresh every 10 seconds. A page's reads must never write
  on every call: each refresh would call the next. `/api/state` is made from parts kept until the pulse names them, `KEPT` (60 s) at most, beside `_quick`, what changes unannounced (terminals, git, the browser's holder), made at every answer (`pulse.mark`:
  a workspace's entry; `pulse.rest`: what no thread's turn changes), so an agent at work costs one entry, not all; its settings part waits for `pulse.zero` and the workspaces' files (`store.workspaces_stamp`), not any project's task. `clock.alerts` is kept until the pulse names a workspace, `rings.due` for the minute. `usage.json` is written quietly (`write_atomic`): an announcement from no workspace (`""`) makes every kept answer again; `/api/mobile` keeps each workspace's rows, and `h2h.ready` its replies ready, until `pulse.own` names that workspace itself (Zero's mail and settings do not), 10 minutes at most: both are polled every minute. Standard library only.
- `swim/branchoff.py`: Cmd+Shift (Ctrl+Shift elsewhere) in a thread's composer, "Start in a new thread": the message starts a
  sub-thread (`POST …/threads/<tid>/branch`) that carries the conversation over: a copy of it (the fork) under 8 % of the
  context window and at rest, else a brief compacted by one step, put in the new agent's prompt (`carried`; it waits, `carrying`,
  until written). Cmd alone, "Send immediately" (`web/dock.js`).
- `swim/rewind.py`, `web/rewind.js`: rewind, the icons on a message the owner wrote. Delete and Edit, on the last one they sent
  (`take_back`: the message and the reply to it leave, or the message is sent again as changed; the session goes back to before it
  as regenerate does, from the reply's `turn`; a turn still working on it is stopped first). Fork, on any of them (`fork`): the
  message, as it is or changed, starts a sub-thread on a copy of the session cut before it (`--fork-session` with
  `--resume-session-at`, `at` on `forked`), or on a brief of the messages before it where no copy can be made (Codex, an old
  reply); the thread it comes from stays. Files are never taken back: the agent is told (`EDITED`, `DELETED`, `FORKED`, the
  `note` of `again`). The owner's only (`…/messages/<i>` PUT, `/delete`, `/fork` in `routes/threads.py`).
- `web/reply.js`: reply to one message, or quote a passage of it. A Reply icon under each of the agent's messages (`replyActs`),
  and "Quote reply" beside a text selected in a message of the conversation; each puts a chip above the box (`#replies`), and the
  next message starts with them as quotes that point to the message (`swim:thread/<ws>/<tid>#<n>`, `replyWith` in `say`). Kept
  in the page per thread until sent or removed. On the phone too (`web/m/`): a message swiped to the right is replied to, and the
  button shows under a passage selected by a long press, once the selection rests (the system's menu is above it).
- `web/across.js`: Zero delegates, one thread, two views. The owner talks to Zero (the phone, the quick bar, Zero's threads);
  work that belongs to a project is its own agent's, so Zero's agent starts a thread there (`origin` on it, `started` on
  Zero's, `agent.projects`: it routes, it does not relay). That thread is kept once, in its project, with its branch, its
  history and its place in the project's lists. In its project it reads as Zero and the project's agent (the brief and what
  the owner sent from Zero are signed Zero's, `acrossWho`). From Zero it reads as the owner and that agent
  (`#/w/zero/t/<project>/<thread>`: `seat` on the route, the data the project's, the bar, rail and lists Zero's, `seatId`,
  `home` in `core.js`): the owner reads the replies as written and answers them, cards and merge too, and what they send is
  marked `via: zero` (`acrossVia`, checked by the messages route). Zero's lists show these threads too, under the one they
  came from (`_delegated` in `routes/threads.py`, `across` on the row), and Zero's conversation has a card per thread it
  started, under the reply that started it, with how it goes (`_there`, `acrossCard`): no turn of Zero's is spent to follow one.
  The phone is Zero's from end to end: there every such thread reads as from Zero (`acrossSeat` in `web/m/mobile.js`).
- `swim/usage.py`: the usage of the subscription, as Claude Code reports it in its event stream; shown in the top bar.
- `swim/onward.py`: onward, the turn after a turn (CONCEPTS.md, Thread). When a turn ends well, `agent._finish` asks
  `decide`, with no model: no card waiting and the plan (`steps`, the thread's own task records) has steps to do, or a
  check failed (once: `fix`), and Swim adds one message signed Swim and marked `onward` (`say`), which `_tail`'s last
  `start` sends. A blocked step is the owner's and holds nothing. It ends at a card, a tool refused, an error, the limit,
  an archive block, a message waiting (the owner's first), and stalls (`why` "stalled", `onward.stalled` on the thread,
  `stalledCard` in `web/blocks.js` with Carry on) when a turn of its own ticked no step, ticked one with no checks block,
  or after `onward_turns` in a row (Zero's preference, 10, 0 for off; Settings → Agents, Carrying on). Its turns are
  automated ones (`waitline._by_itself`) and wait for the reserve whoever the agent (`budget.holds`). The page draws
  its message as one muted line (`m.onward` in `web/thread.js`). Agents are told in "How to reply": a plan is carried
  out, dated work is an event, an approve block only when asked or costly to undo. Standard library only.
- `swim/experiment.py`, `swim/race.py`, `routes/experiment.py`, `web/experiment.js`: experiments and races (CONCEPTS.md,
  Thread), after karpathy/autoresearch. `!!experiment <goal>` (a number first: the most tries; `cmd: <command> | lower`
  gives the measure): `experiment` on the thread; the agent proposes the measure in an `experiment` block (`parse`, kept on
  the reply, a go-ahead card, `experimentProposal`), the owner Starts it (`start`: the baseline, measured by Swim). Then each
  turn that ends well is judged by Swim, never the agent (`after` from `agent._finish`, after the commit, in place of
  onward; `judge`: the command run in the worktree under `confine.wrap`, its last number or `pattern`'s; better kept, else
  `git reset --hard` to `best_sha`; no number, a crash), and the next turn starts with an `onward` message marked
  `experiment` (automated, waitline.py). Ends at `budget` or `PATIENCE`; a card, an error, an archive block or the owner's
  message pauses it (`paused`, Resume). `!!race <models or a count> <brief>` (`entrants`: opus, sonnet, haiku, fable,
  codex): `race` on the thread, held for a confirm card with `estimate` (the median `cost` and `turns` of the workspace's
  recent threads, counted per thread by agent.py, beside `budget.left`); Go ahead (`go`) makes one background sub-thread
  each (`racer` on it, `runs_on` for Codex: the runner `agent.start` uses), with `!!experiment` too each one an experiment.
  A racer never merges itself nor posts to the race (the routes refuse); once none is at work (`ended`) the owner picks
  (`standing`, `pick`: merged, every entrant archived). Writes the owner's only. Standard library only.
- `swim/budget.py`: the specialists' budget. A reserve, not a cap: a specialist's turn that no message of the owner's asked
  for (its calendar, a habit, Swim) waits while less than `agent_reserve` % (Zero's preference, 30) of the five-hour or
  weekly window is left (`holds`, in `agent.start`; `reserve` on the thread), and `wake` starts it, from the later routine
  (commands.py). A turn that started always finishes. Each run's `total_cost_usd` is kept per agent and day in Zero's
  `runs/spend.json` (`spent`); the agent's page (`budget` on its route, `budgetHTML` in `web/agents.js`) and its prompt
  (`prompt`, in `agents.prompt`) show its week, what is left of the windows and its email cards not yet sent (`cards`).
- `swim/terminal.py`: terminals (commands left running and shells to type in, bound to a thread's
  worktree or to the folder) and the shortcuts that start them. An agent is told the running ones, one line each (`prompt`),
  never their output: it reads one when it needs to (`GET …/terminals/<id>?lines=`), and what it types there
  (`agent_types`) is put to the owner first, each time, whatever the preferences (`permissions.owner_says`, as the pilot's final clicks).
- `swim/ptyhost.py`: the small detached program that holds one terminal. Standard library only.
- `swim/setup.py`: sets up a workspace made from a folder that already holds a project: Main reads it in a
  first thread, writes what it learns to the knowledge base and sets the launch buttons.
- `swim/projector.py`: the projector, the panel beside a thread. An agent's project block makes
  projections: a file it made, copied to `.swim/projections/<thread id>/<id>/`, or an address. The owner
  may bookmark one in the knowledge base (`bookmarks/`, bookmarks.py), or pin it: an artefact, a central piece of its thread (`artefacts` on the
  thread, by title; `projector.pin`), its tab first and never closed, the thread's projector held open (`projHeld`), told to the agent (`projector.prompt`). The agent pins one itself with ` | artefact` after the title in its project block (`adopt`), but never one the owner unpinned (`unpinned`). The site on screen in the browser and a file opened from a link are pinned too (`keep`: a projection that is an address, or a file's path, read where it is). A thread with artefacts has a pin in the lists (`artBadge`); on the phone, a switch above the thread shows one in the conversation's place (`artsDraw` in `web/m/mobile.js`). A projection a reply makes opens at once, but never over what the owner
  works in (a file they opened, a view that says it is `busy`): there its tab comes with a dot. A Markdown file projected again under
  the same title is one live view of its file (`projLive`): the tab on screen stays as it is, and agents are told not to project it again. `web/projector.js` draws them, one entry of `SHOWS`
  per kind (image, page, table, document), and holds the browser, which is the projector's own tab.
- `swim/files.py`: files a conversation names, opened in the projector to read and edit. md() marks text that reads as a
  path (`isPath` in `core.js`); `web/files.js` asks the server which lead somewhere (the thread's copy, then the folder, then
  the knowledge base; only under the folder or the owner's home; a `.env` the folder's first, its thread copy being one; a bare name
  not found there, the one file of that name a few folders down, `_below`; a file git ignores, the folder's, `_folders`), makes those links, and draws a folder as an explorer beside
  an editor, a file in the editor with the explorer folded (a text area over its highlighted copy, no dependency). A save is
  refused when the file changed on disk since it was read. A save in a thread's copy is committed on its branch at once, that
  file alone (its Merge button shows), and the agent is told at its next turn (`owner_saved` on the thread, `files.told`). Its routes (`routes/files.py`) are the owner's only.
- `web/mdview.js`: the Markdown viewer and editor of the projector (one entry of `SHOWS`, `markdown`): every .md text, a file a
  conversation names or a projection, edited and saved with `stamp` (for a projection, the file it was made from, its `source`, while it is there; else its copy). The text is edited as it reads, never as code:
  the drawn text is the editor (contenteditable). The source is cut into blocks (`mdBlocks`), each drawn by `md()` as one element
  that remembers its source; a block not touched is saved as it was, one touched is written back from the screen (`mdOfBlock`).
  A table, a code block or a drawing is one piece, edited as Markdown from the menu or a double click. Cursor first: a right
  click gives the menu (edit, annotate, level, lists, quote, bold…; Shift for the system's); a selection shows two icons, Edit and
  Annotate (Ctrl+E, Ctrl+A on a Mac; Alt elsewhere). Annotate attaches the note to the next message (`annotateAttach`,
  `docNoteMd`). A note is a comment in the margin, level with its passage, its quoted words tinted, and stays until done: waiting,
  then sent (kept in the browser's storage, `mdnotes`), done when its passage changed on disk (`mdNoteDone`) or the owner resolves
  it; the agent's answer, a line `Note <id>: …` of its reply (`mdNoteReply`), shows under it. An Edit is such a note too; Edit sends it now and the agent changes that passage only, keeping its
  style (`docEditText`); the file is read again when it changes, every few seconds while the text is on screen, and only the blocks that differ are drawn again (`patch`; the owner's place, cursor and unsaved changes kept, `merged`; never under a note being written), and Undo puts back the text from before. The letters of a passage
  sent for an edit or with a note shuffle (`mdShuffle`), on a copy laid over the text, never in it, for as long as the agent has it
  (its turn runs, the note not answered); meanwhile that passage cannot be typed in, so both never change the same place at once. The helpers that need
  no page are tested in `tests/desktop/mdview.test.js`. The phone's page has no editor: it draws the text.
- `swim/blocks.py`: blocks a reply holds for the owner to answer with a click: `questions` (drawn as an A2UI surface, surfaces.py),
  `tradeoff` (options with what each one marries us to), `confirm`, `approve` (the plan), `checks`, `habit` (a habit proposed or changed, with conflict warnings, Add or Dismiss) and `later`
  (what is not for now, added to the backlog with a click, the task keeping its `origin` thread; `backlog.py` sets each
  item against the backlog, and one that repeats a task there amends it instead). One decision, one card: when two cards of a reply offer the same choice
  (their options' labels, normalized, half of the smaller card's in the other and two at least), `one_card` draws only the more specific,
  `CHOICES` from basic to specific (questions, tradeoff, compare; one entry per kind), the first of two alike; of a
  questions block only the question that repeats goes, never set against another question of the block. No model; the text stays, the trace is `merged` on the message. A reply's
  decision cards wait for each other (`web/held.js`): an answer is held in the browser while another card of the same reply is open,
  the last sends them all as one message, Send now sends early, and a message typed in the box takes them along. Kept on the
  message; `web/blocks.js` draws them, and `why` on a thread (`blocks.why`, set when a turn ends: reply, blocked, lock, waiting, error) is one icon left of its title in the lists (`whyIcon`, `web/inbox.js`), and the cards Swim makes itself: files changed (`changed` on a message, from
  `store.changes`), the session limit (`limit` on a thread) and an error (`failed`), both carried on by
  `agent.limit_routine`, and context almost full (compacted in place, `agent.compact`: Claude Code's `/compact` alone as the turn's prompt,
  also from the model menu; or carried on in a fresh sub-thread, `agent.fresh`).
- `swim/catalog.py`: the catalog, the MCP servers an agent can reach (Figma, Resend, Supabase, Google Cloud…), as data in
  `catalog.json`, one entry each with its routes: a remote MCP server, or a local one this computer runs. Settings adds
  one in a click (`web/catalog.js`, logo buttons under Connections), which makes a connection (`settings.py`). A Composio account is never a route: Apps
  (`web/access.js`) is the one place to connect one, its usual apps as logo buttons (`PICKS`). Swim's own Google sign-in (the entries with
  `google_api`, the Cloud project strip) is hidden, `NATIVE_GOOGLE` in `web/catalog.js`: Google accounts go through Composio.
- `swim/clis.py`: command-line tools an agent runs from its shell (railway, gh, vercel, fly, supabase, wrangler), as data in
  `clis.json`, one entry each: the names of its program, the tokens it reads from its environment, and the read-only command
  that says whose a token is (`check`, the one thing Swim runs itself; kept in the workspace's `runs/clis.json`). Per workspace
  only: a tool is a workspace's once it holds its token as a key of its own; for the others an agent's run gets a token that
  is none (`guard`, `NONE`), so the owner's own login on the computer is never an agent's. Standard library only.
- `swim/shellkeys.py`: keys kept out of an agent's shell. A route of the catalog may say `"shell": "<another key>"` (Meta Ads
  first): its own key, one that can spend, goes to its MCP server only, where the gate reads every call, and never to a
  run's environment (`sift`, from `settings.effective`: taken out of `env`, named in `unset`, whatever the workspace ticks);
  the key named there, a read-only one the owner adds for report scripts, is given once the service itself said it cannot
  write (`CHECKS`, one entry per key: Meta's `/me/permissions`; kept by the token's hash in Zero's `runs/shellkeys.json`),
  else held with why (`held` on `effective`). Agents are told (`prompt`); Swim's own reads take the read-only one when
  there is one (`reads`). An agent's run is still the owner's user: this closes the script that reads its environment,
  not one that goes looking for Swim's files. Standard library only.
- `swim/connect.py`: the `connect` block, an agent asking in its reply for an outside service its workspace lacks, whatever the
  kind (one entry of `CONN_KINDS` in `web/connect.js` each): a command-line tool (a token pasted), an MCP server of the catalog
  (added, then ticked for this workspace), an app (an account ticked, or Composio's sign-in page). Kept on the message as
  `connect`, ids and reasons only; what is connected is asked when the card is drawn. The owner's click only
  (`routes/connect.py`); once all is connected the card tells the agent in a message. `web/connect.js` also draws
  "Command-line tools" in a workspace's Preferences, under Access.
- `swim/reports.py`: reports to Swim's makers. An agent of any workspace that meets a bug in Swim, or sees a piece it lacks,
  writes a `report` block (kind, title, where, then the text); it becomes an issue on Swim's GitHub (`REPO`), which will be public.
  Nothing private goes: the agent is told to describe Swim and never the owner's project, and `scrub` takes out what Swim can find
  (key values and what looks like a token, addresses, phones, the home folder and the workspaces' folders, the workspaces' and
  People's names, private hosts and addresses) before the card is drawn, and again when it goes; `context` adds the version and
  the system. `web/reports.js` draws the card: edited in place, what was taken out said, issues alike (`similar`) to add it to
  instead, sent with the owner's click only (`routes/reports.py` refuses an agent). The token (`GITHUB_REPORTS_TOKEN`) is
  pasted once on the card, a key of Settings in `settings.PRIVATE`: never given to an agent.
  Fix it, on the card: the owner's own contribution, on their subscription (`reports.fix`): a thread in the workspace whose
  folder is the code Swim runs from (`source`; none, the button says why), briefed to research the report and today's best
  practice before deciding and coding, then test, and write the pull request a maintainer can judge alone (`FIX_BRIEF`: TL;DR, background, the problem, research
  with its links, the change file by file, tests, risks), merged as usual, and sent as a `contribute` block (contribute.py) where the workspace is a clone of `REPO`.
  It runs on Opus 5.5 or Fable 5.2 only (`fix` on the thread, `fix_model` in agent.py, refused by the model route); the
  report links to it (`fix` on the report).
- `swim/contribute.py`: a change to Swim sent back as a pull request. An agent of a workspace that is a clone of the public
  Swim (`is_clone`: a remote named `…/swim` on GitHub; only there is it told, `prompt`) ends its reply with a `contribute` block
  (title, text), scrubbed as a report is. On the owner's click alone (`routes/contribute.py` refuses an agent), the server forks
  `reports.REPO` to their account, pushes the thread's branch there as `swim-<tid>` (the token in that one git command only, as
  `http.extraHeader`, and taken out of what git says) and opens the pull request; pushed again once the branch moved, it updates
  it. The token is `reports.KEY`, a classic one with `public_repo`. The guard (`check`): every commit the push would send (on the
  branch, not in the public main, read with `ls-remote` and fetched into `refs/swim/public` when missing) must have been made
  on a thread's branch, on its first-parent line since its oldest reflog entry; a commit made anywhere else (a private history,
  the owner's own) or a change under `private/` refuses it. `web/contribute.js` draws the card. Standard library only.
- `swim/mcpcheck.py`: checks a connection: starts its MCP server as an agent would and lists its tools, or says
  why it cannot (not installed, key refused, wants a sign-in, nothing at the address). Standard library only.
- `swim/explorer.py`, `web/explorer.js`: the explorer, the one component wherever files are browsed (its mockups in
  `design/explorer/`, `e-explorer.html` the one built). Two views of one folder, switched by a toggle or G and kept per source:
  columns (Finder's) and a grid (folders as chips, files as cards with thumbnails, a lightbox for images); the same path,
  selection and preview pane in both, a filter that also takes a typed path, empty and loading states. Laid out by its own
  width (a container query), so it fits a modal, Settings or the projector's side pane. What it browses is a source, one entry
  of `XSOURCES` (list, peek, image, mkdir): `disk`, the machine Swim runs on (`/api/folders…`, `routes/explorer.py`, the
  owner's only; an image served sandboxed for its thumbnail). A Drive is another entry. `explorerPick(start)` is the folder
  picker (adding a workspace). Its classes are its own (`x`-prefixed): the page has a `.file` of its own. Pure helpers tested
  in `tests/desktop/explorer.test.js`.
- `swim/apps.py`: "Open in": hands a folder to another app on this computer (only for the page on its own screen).
- `swim/remote.py`: remote mode, Swim on an always-on machine (`private/docs/HOSTING.md`). A request is local when it comes from
  loopback, names it and went through no proxy; one from the network (Tailscale Serve, `SWIM_BIND`) is the owner's only
  with the owner token (`swim token`, a cookie or `Authorization: Bearer`) or a `Tailscale-User-Login` in `SWIM_OWNERS`.
  `request.state.local` tells a route which; `/api/state` gives it to the page as `host`, and what needs the Mac itself
  (Open in, Contacts, the folder picker, the sign-in's browser) says so. `swim/relocate.py`: `swim relocate`, the
  old paths named again after the folders moved to another machine. `scripts/test-linux.sh` runs the suite on Linux.
- `swim/confine.py`: Swim comes first on a server. Its service names a systemd slice (`SWIM_SLICE`, `swim-agents.slice`, with
  its own memory limits and a small share of the processor, set up by `private/scripts/install-server.sh`); each agent's run,
  terminal and step starts in it (`wrap`: `systemd-run --user --scope`, the same PID), so a build that fills its memory slows
  itself, never the server. Unset elsewhere (the Mac, tests): commands run as they are. `lean`, first thing at start, caps glibc's
  malloc arenas at two (`mallopt`): with one per thread the server kept what it once took, 1.4 GB after a day. Standard library only.
- `swim/leftover.py`, `web/leftover.js`: left running, what a thread's agent started and left behind once its turn ended (an
  experiment, a dev server). Every run carries `SWIM_WS` and `SWIM_THREAD` in its environment and what it starts inherits them,
  so a live process of this user holding them, of a thread not at work, is one (`left`; /proc on Linux, `ps -E` elsewhere; read
  on demand, never kept; terminals and steps carry no tag). Listed in Preferences → Agents (every workspace's in Settings) with
  its thread, memory and age; Stop ends it and what it started (`stop`, the owner's only, a listed process only). Nothing is
  stopped by itself; the thread's agent is told at its next turn (`prompt`). Standard library only.
- `swim/devproxy.py`, `desktop/devproxy.js`: the dev proxy. With Swim on another machine, a project's dev server listens on
  that machine's localhost. `/dev/<port>/…` carries HTTP and WebSocket (hot reload) to `127.0.0.1:<port>`, the owner's only, and
  leaves a `swim_dev` cookie: with it, a path Swim does not answer itself (`/src/main.tsx`) goes to the same server, so no `base` is
  needed (`/dev/off` clears it). The window rewrites `http://localhost:<port>` to `<swim>/dev/<port>` (`through`) when Swim is not
  here: the pilot's `open`, the pane's address bar; the projector frames an address the same way (`devUrl`). The window's code is the Mac's checkout, which may be behind: the server (`pilot.act`, from where the window asked, `_far`) and the page (`devFar`) rewrite too. Needs `websockets`.
- `swim/deps.py`: what a thread's worktree lacks, since git carries only tracked files. `deps.bring` (when a worktree is made and
  at each terminal start in it, `terminal.place`) links the folder's `node_modules` (root and packages two levels down) when the
  lockfile is the same, else the branch installs its own, and copies ignored `.env*` files that are missing. The link is put in git's
  `info/exclude` (a symlink is no directory to `node_modules/`), so a commit never takes it. Standard library only.
- `swim/buildhost.py`: the build machine, another computer of the owner's where a workspace's agents build and run what the
  server cannot (a macOS app), off until set in Preferences → Access (`buildhost` in workspace.json; `web/buildhost.js`). An agent
  calls `POST …/build` (`routes/buildhost.py`): its thread's folder is copied there (rsync, less what git ignores: its .gitignore rules passed one by one, `excludes`, since the Mac's openrsync reads none; to
  `~/swim-builds/<workspace>/<thread>/`) and one command runs in it over SSH. A run is waited on half an hour, or `wait` seconds (up to `LONGEST`, six hours). A command starting with one of the owner's `allow`
  lines runs at once; any other is put to the owner first (`permissions.owner_says`). Swim's own key (`$SWIM_HOME/buildhost_ed25519`)
  may only call the gate there (`GATE`, installed by the line the owner pastes, `install`): copies into `swim-builds/`, runs from a
  thread's folder, a log. gate.py asks before an agent's own ssh there. What builds leave there is given back (`sweep`, nightly from tidy.py; `drop` on archiving): a thread's folder, with the Xcode DerivedData made from it, once the thread is archived or gone or has not built for `IDLE_DAYS` (`runs/buildhost.json`), through the gate's `swim-list` and `swim-drop` (`GATE_VERSION`: an older gate says to paste its line again; Clean up now in Preferences). Standard library only.
- `swim/legacy.py`: Swim was called Swarmy. What still answers to the old name (the `SWARMY_*` variables, the <!-- legacy-name -->
  `X-Swarmy` headers, `swarmy:` pointers, the `swarmy` command and the `swarmy/` shims that the old code and agents <!-- legacy-name -->
  started before the rename still call) and the one move from the old places (`~/.swarmy`, each `.swarmy/`, the <!-- legacy-name -->
  `swarmy/<id>` branches, Claude Code's conversations), run by `store.init`, links left at the old places until no agent <!-- legacy-name -->
  works. The one place that names the old name, with `desktop/legacy.js` and the lines marked `legacy-name`;
  `scripts/rename-to-swim.py` renames a checkout and leaves them, and brings a branch started before the rename up to it.
- `swim/desktop.py`: `swim app`, which starts the desktop window (and the server if it is not running), or shows a
  Swim on another machine (`--server`, `--token`, kept in `$SWIM_HOME/desktop.json`). `swim app --install` makes `~/Applications/Swim.app`: Electron's app copied and named Swim, so the window is that app,
  one icon in the Dock (Launchpad, Spotlight). Its start (`Resources/app/index.js`, `desktop._start`) runs `swim app --prepare` (a
  pull, the window's packages when it changed them, the server started when none listens), then this checkout's `desktop/main.js`;
  a second launch shows the window already open (`requestSingleInstanceLock` in `desktop/main.js`); a switch of server relaunches it
  (`SWIM_BUNDLE`). Made again when Electron changes version (the log, `~/Library/Logs/Swim.log`, says so).
- `desktop/windows.js`, `desktop/layouts.js`: Swim's windows and the screens they go on. Each window has a role (`main`,
  `projector`: the projector alone, which then holds the browser pane; `day`: the owner's day, `#/w/zero/day`, a simple page
  until it is built), and they pass each other messages (`win:send`; `web/windows.js`: the projector's window follows the main
  one's page, an annotation goes to the main composer, a link of the day's opens in the main window). A layout is a set of
  screens plugged in and each window's place on them, kept in `$SWIM_HOME/screens.json`; recognized at the start and when a
  screen is plugged in or out (by ids, else by sizes left to right), unknown: one window as always. Settings → Screens
  (`web/screens.js`) keeps the places of the layout plugged in, renames and removes the others. `layouts.js` is pure, tested.
- Expose (`web/projector.js`, `desktop/windows.js`): with two screens or more the projector's bar has an Expose icon. That place's
  projector goes to the `projector` window on the screen it was last on (`layouts.exposeAt`; moved, resized or closed, it is
  remembered as `last` in the layout, `layouts.remember`). Exposure is per place (`projexposed` in the browser's storage): the
  window follows the main window only to a place that is exposed, else it stays as it was; its left rail has a tab per
  workspace in its colour, the exposed threads under it, each with a button that opens it in the main window (`data-main`, `go` with `focus`); its width is dragged at its edge (`#projrailgrip`, `projrailw` in the browser's storage). A screen gone: the window closes and the projector is back in the main
  window (never a second window on one screen); the owner closing the window clears every exposure (`win:dismissed`). The
  browser pane is in one window at a time, the one that showed it last.
- `desktop/capture.js`, `desktop/capture-preload.js`, `web/capture.js`: the microphone and the camera in use, a blinking red dot
  top left of a workspace's square on the rail (its state icon goes below). Each page of a browser pane runs a session preload
  that wraps getUserMedia in the page's world and follows its tracks until stopped or ended (`hook`), saying only "audio, video"
  (`pane:capture`); main.js keeps it on the view (`v.capture`; a capturing pane is busy, never unloaded) and sends the sum per
  workspace to Swim's pages (`browser:capture`, `capture.tally`). Swim's own page (voice) is counted for the
  workspace on screen when it asked. A project lights its workspace's square.
- `desktop/dialogs-preload.js`: a site's alert, confirm or prompt in a pane shows as the system's dialog with Swim's icon; a
  session preload (registered as capture's, `capture.watch(ses, name)`) starts its text with "<site> says:", as Chrome does, and first brings that tab on screen (`pane:dialog`, `back`).
- `desktop/server.js`: the tray's Server entries: which Swim the window shows (kept in `desktop.json`, as `swim app --server`
  keeps it). A switch quits with code 75 and `swim app` (`desktop.main`) starts the window again; `swim app --autostart on` opens it at login.
- `desktop/`: the desktop window, an Electron shell around the web app, which gives the projector a real browser. Plain
  JavaScript, no build step. The web app draws the pane's frame; `desktop/main.js` puts the page on it. Each thread has its own
  pane, a live page kept loaded when the owner goes elsewhere, and a workspace one more for its pages outside a thread
  (`desktop/panes.js`, pure, tested: a place is `<workspace>/t/<thread>` or `<workspace>`, as `projPlace` in the web app); all of a
  workspace's panes share its profile, so a sign-in holds in every thread. The page asks for its place's pane
  (`browser.show(rect, url, wid, tid)`), keeps where each was under its place (`browserKey`), and drops news of a pane it left (`browserState`).
  Panes at rest (`desktop/rest.js`, pure, tested: `plan`): a pane out of view is a hidden page, which Chromium slows down by
  itself; never frozen through the debugger (`Page.setWebLifecycleState` marks the page hidden for good: shown again, it
  took no click nor wheel). Out of view an hour, or when more than 8 are loaded (the one left longest ago first), it is unloaded: closed, its history
  kept with each page's scroll and form values (`navigationHistory.getAllEntries`), and restored when next shown (`unload`, `rested`).
  Never a busy one: on screen, a meeting, playing sound, its console open, an agent at work in it.
  The browser has tabs (`web/projector.js`): a place's first (id ''), the one its thread's agent acts in; more from the + button or Cmd+T
  (`b:<id>`, `newTab`), kept per place in the browser's storage (`btabs:<place>`, `browserTabs`, `browserTab`); and one per site a reply
  projected (`p:<projection id>`, `openProjection`). Each is a pane of its own (`<place>#<tab>` in panes.js, `paneKey`), closed with its tab
  (`browserTabClose`, `browser.close`). A right click gives
  a browser's menu (`desktop/contextmenu.js`, pure, tested: by what is under the pointer, a link, an image, a field, text, the page);
  on a link, the owner's own browsers and each of their profiles (`desktop/browsers.js`, one entry of `BROWSERS` per browser).
  The browser's Console button opens the pane's DevTools; Annotate (`desktop/annotate.js`, `web/annotate.js`) lets the owner
  point at a part of the page (a script put in the page outlines it, a click picks it and reaches nothing of the page),
  comment on it in a tray, and attaches it to the next message: a note (the comment, a unique selector, its parents, tag,
  text, HTML, the component and source file a development build names, styles, box, the console's last warnings and errors)
  and its picture, outlined. The box is context only: the selector finds it.
  An HTML page projected is annotated the same way: the picker is one file, `swim/pick.js`, that the pane sends as text and the
  server adds to a projected page with `web/framepick.js` (`projector.with_find`); `web/annotate.js` asks it by postMessage, and
  the desktop window takes its picture (`DESK.shot`). The note names the file the projection was made from.
  Holding Option does it too, while held (`annotateOption`): pressed alone a moment (an accent, Option+E, never), in Swim's page,
  a projected page (framepick.js) or the pane (`browser:option`); let go, it stops, but for a tray still open.
  Made in the projector's own window, the note goes to the thread the page belongs to: the main window goes there first
  (`annotate` with its `hash`, `web/windows.js`). The main window, loaded, has the projector's window load again (`reload`).
  A meeting in the pane may share a screen or a window (`desktop/share.js`): the Mac's own picker, or else a dialog of the screens and windows.
  A meeting in a pane that leaves the screen (another workspace, the projector closed) floats in a small window above
  everything, still live (`desktop/mini.js`); back in the projector it sinks, and closing it shows it in Swim again (`browserIn`).
- `swim/permissions.py`: tool preferences (global, then per workspace) and the approvals an agent waits on. What each
  notch of the Tools slider lets through by itself is one table, `LEVELS` (level, folder, judge, ask; `level`), given to the
  page in /api/state (`tools.levels`): the Tools list says per tool where its value comes from (the slider, Settings, saved
  here) and marks an Always accept that goes further than the notch (`toolSays` in `web/approvals.js`); under the slider,
  "Make them ask again" sets the workspace's own back to ask (`further`, `ask_again`, `POST …/tools/ask-again`, the owner's only).
- `swim/gate.py`: the small program Claude Code calls to ask for an approval. Standard library only.
- `swim/composio.py`: apps. The owner's accounts on outside services, connected once through Composio
  and ticked per workspace (a new one is ticked once, in Zero or in the workspace it was connected from, its `homes`;
  `offered` remembers it, so an untick stays); opens the session a thread's agent reaches them by. Standard library only.
- `swim/access.py`: access, which workspace may use what Zero connects: an account, a connection, a key. The one place
  that writes a workspace's `accounts`, `connections` and `keys` (`grant`, `POST /api/ws/<id>/access`, the owner only), and
  that knows the rules: an account connected from a workspace or signed in to in its browser is its own, a recorder is
  ticked nowhere, one that does not work waits for its sign-in, the Composio key goes to no agent. `table` says what is on
  where and why a tick cannot change; `identity` lists together the accounts of one label or address. `web/access.js`
  draws the Access tab from it: a grid with a column per workspace in Settings, one column in a workspace's Preferences.
- `swim/people.py`: the owner's address book, kept once in Zero's `.swim/people/`: people, the
  interactions with them, matching and merging, and the importers (Mac Contacts, vCard, LinkedIn's export). The domains
  its people write from (`known_domains`, webmails `FREE` aside) vouch for their mail (never cold); a person's page takes
  a domain out in one click (`drop_domain`, `POST /api/people/domain/remove`, the owner's only).
- `swim/directory.py`: who the owner could add to People: the address book's other people, and everyone
  they wrote to in the last two years from the workspace's mailboxes (read through mail.py's services once a day,
  kept in Zero's `runs/directory/`, never committed). Also each person's mail conversations, one line each.
- `swim/portrait.py`: what we know about a person, a few lines a step writes from their notes, interactions
  and mail; and the line a thread leaves in the timeline of the people it was about, when History writes it.
- `web/projects.js`: projects. A workspace is a hard perimeter (access, mail, a number on the rail); a project is a workspace
  that lives in another (`under: "<workspace id>"` in its workspace.json, `store.is_project`; any workspace, Zero too, never a
  project in a project, and a workspace that has projects cannot become one): the same folder, threads, knowledge and agent,
  numbered after its workspace (`0a`, `0b` under 00, `3a` under 03) and wearing its colour (none of its own: Zero's neutral palette under Zero, `_workspaces`), off the rail (its workspace's entry counts what its
  projects hold, `railEntry`, and is lit while one is on screen), listed on its workspace's home (`projectsDraw`, from `open`
  and `latest` of its /api/state entry). Graduate, and "Make it a project there" with the workspace picked, are in the
  Danger zone (`projectSection`), the owner's only. A project has no settings of its own: while it is in a workspace
  its agents run with that workspace's access, keys, tool preferences, model, runner, parts, specialists and People
  (`store.inherited`, `store.perimeter`; read by `settings.effective`, `settings.runner`, `composio.session`,
  `permissions.resolve`, `store.general`, `people_on`, `part_on`), its own file left as it was for the day it graduates; its
  Preferences are the Danger zone alone and the Access grid has no column for it (`access.grant` refuses; the move is
  refused while it has accounts ticked). Its browser stays its own profile but is signed in as its workspace's: the
  synced profiles its workspace ticks go to it too (`cookiesync.plan`), and shared sign-ins are its workspace's files
  (`signins._dir`, `sharers`). Only an agent's run inherits: mail, calendars and the routines read a workspace's
  own lists, so a project is never a second reader of its workspace's mailboxes. A project whose workspace is gone counts
  as a workspace again (`store._workspaces`); a slug renamed is followed (rename.py). Everywhere else a project counts as a workspace.
- Parts: Knowledge, Agents (the specialists) and Principles are on in a workspace until switched off in its Preferences →
  General (`off` in workspace.json, `store.PARTS`, `store.part_on`; Zero keeps all three). Off, its tab is hidden (`partOn` in
  `web/core.js`, the router sends its address Home), `agent.system_prompt` leaves its section out (Agents off: the skills
  library alone, `agents.roster`), Noctambulist indexes nothing and the quick bar finds no knowledge file. Nothing is deleted.
- `swim/bookmarks.py`: the owner's bookmarks, `knowledge/bookmarks/<slug>.md`, one pointer per address (title, `<address>`,
  `Saved <day> by <who>.`, a note), the same address saved again updating its file; made with the first one. Each save
  writes its line in `index/bookmarks.md` too (`indexed`, one per bookmark, newest first). The bookmark icon on each
  projector tab, on hover (`tabMark` in `web/projector.js`; filled once saved, then a click opens it in Knowledge): the
  browser's page where the owner is now, or a file opened from a link (`file`, its pointer), through `POST …/bookmarks`
  (`routes/bookmarks.py`, the owner's only); a projection through `projector.promote` (its address, or a pointer to the file
  it was made from). A file's address is `swim:doc/<ws>/<path>` in the knowledge base or uploads, else its path, a worktree's
  named in the folder (`pointer`). A bookmark picked in Knowledge opens its address or its file in the projector.
- `swim/records.py`: records, a workspace's typed data in `.swim/records/<type>/<id>.json`, and the
  gate every write to it goes through: it refuses what does not fit the type. Two types: the task, of three
  kinds (goal, group, task) that nest, with a due day and the thread it came up in (`origin`); a thread's plan is task records, the rest is the backlog.
  And the event, on the calendar, for the owner or for an agent. And the habit, the mail filter, the calendar filter and the call route. And the owner's day and week (day.py). And the books' four (books.py).
- `swim/books.py`: the books, what the Administration panel counts (`books` in a workspace's `panels`). Four more record
  types: the invoice (money in, or a bill), the payment (tied to the invoice it settles), the filing (a tax return for one
  period) and the fact. Amounts are whole cents and every sum is Python's: a model reads documents and proposes records,
  it never adds up. An invoice or a payment an agent writes counts for nothing until the owner confirms it (`confirmed`,
  kept by the gate). A tax regime is data, one entry of `regimes.json` (its taxes, when a return is due, the lines of its
  return): another country is another entry. Payments come in from a bank statement as CSV, and from services read with a
  key, one module per entry of `SERVICES` (`stripe.py` first: invoices, what was paid on each, payouts; read-only, API
  version pinned, the key a workspace key). `take` stores what a service gives, once by its `external` id, counted at
  once (`records.TRUSTED`); a payout is a `transfer`, paired with the deposit a statement shows. `wave.py` is the second (invoices, through its
  GraphQL API). A bank with no export and no API (Venn) is read on its own page by an agent with the pilot, which posts the lines
  to the statement route (`rows`). A filed return keeps what it came to (`remit`) and is closed by the payments tied to it (`filing`
  on a payment, proposed from the bank line of that amount; `owing`, `remind` for the task as its due day nears).
  `regimes.py` reads `regimes.json` and names a tax by the regime (`code`).
  Each morning a late invoice gets a task in the backlog. `hire` makes the Bookkeeper, a specialist with a ready brief.
  `web/books.js` draws the panel: Money in, Money out, Payments, Filings, Facts.
- `swim/intake.py`: intake, documents read into the books as proposals by one step: a receipt, a bill or an invoice as a
  file (dropped in the panel, or handed over by an agent: `POST …/books/receipt`), which the model reads itself
  (`steps.run(files=…)`: the one step with a tool, Read, on copies alone in its folder); and each morning the mail that talks of
  an invoice (`WORDS`, then the step on Haiku, from a playhead in `runs/intake.json`). The step copies what is written; Python
  parses the amounts, names the taxes, checks they add up and looks for the same one already there. Written by "Intake":
  nothing counts until the owner confirms. A PDF attached to a mail is fetched from the mailbox and read with it (`attached`;
  Gmail, through `Gmail.message`'s `files` and `Gmail.file`); where it cannot be (Outlook), the mail is listed for the owner (`unread`).
  `one` reads a single mail on demand (`POST …/books/intake` with `mail`) and answers what the step made of it and `why`.
- `swim/pilot.py`, `desktop/pilot.js`: the pilot, an agent acting in its workspace's browser pane (open, read, click, fill,
  select), for a service with no API the owner signed in to there (a tax office's portal). The server queues one command
  at a time, the desktop app asks for it, does it and hands back the page: its text and its parts, each with a `ref`. A
  click that looks final (Submit, Pay, Send…, a submit button that is no step of the form, `STEP` in page.js, or Enter outside a search field) is put to the owner as an approval in the thread, whatever the
  preferences; a password field is never typed in. Told to the agents of a workspace with the Administration panel; the others
  are told only open, read, shot and `console` (`pilot.dev_prompt`), to check a page they build. `console` gives what the page
  wrote in its console since it loaded (kept per pane by `desktop/annotate.js`, `watch`), and every page answer carries its `errors`. In the desktop window an agent acts in its own thread's pane (`tid` on the command; `per=thread` on the window's `next` says it has them), so threads never wait for each other there; a browser that is one for the workspace (the server's own, an older window) is held by one thread at a time (`_take`, by `_which`, until its turn ends). The page is told which threads' agents are at work in their pane (`browsing`, and `held` for the workspace's one, in
  /api/state, pulsed when it changes): meanwhile the projector navigates that pane only by the owner's own hands, never by itself
  (a place's tab restored, a site a reply projected, the pilot's own `open` shown: `auto` in `web/projector.js`), and names the thread in its bar.
  With the desktop window closed, the pilot acts in the server's own browser instead (`swim/headless.py`: Chromium through
  Playwright, optional, `swim browser install`; one worker thread, one profile per workspace). What runs in a page, `look`
  and `touch`, is one file for both browsers, `swim/page.js`.
- `swim/cookiesync.py`, `desktop/cookies.js`: browser profiles synced, the owner's own browsers lending their sign-ins. In Access
  (`web/browsersync.js`), the browsers found on the computer the desktop app runs on, each with its profiles (`browsers.list({ all })`):
  one picked and Synced is a fourth kind of thing ticked per workspace (`browsers` in workspace.json, access.py; the list in config.json).
  The desktop app reads its cookies there (Chromium's SQLite file, decrypted with the key of the Keychain or the secret service;
  Firefox's in clear; on a copy, with Node's SQLite or the sqlite3 command; Chromium on Windows is not read) and puts them in the
  browser of each workspace ticked: hourly, at the start and on Sync, only what changed in the owner's browser since (`changes`);
  unticked or removed, the ones it put and nobody changed are taken back out (`leftovers`). The server keeps the list, the ticks
  and each sync's outcome, never a cookie; its routes (`routes/cookiesync.py`) refuse every agent.
  Each profile has its own partition in each workspace ticked (`desktop/profiles.js`: `persist:browser-<wid>.<pid>`, beside the
  workspace's own), so two accounts of one site never share a jar. The browser shows one at a time (`active` in `desktop/main.js`:
  the owner's choice, else the first ticked, else Swim's own), picked from the chip in its bar (`web/browserprofile.js`, a native
  menu: an HTML one would open under the pane) or by the pilot's `profile` on a command; whatever reads "the workspace's
  browser" (the pane, the pilot, signins.js, sessions.js) reads the one shown. A switch makes a pane on the other partition, on
  the same page; nothing is emptied.
- `swim/signins.py`, `desktop/signins.js`: shared sign-ins, the sites whose sign-in a workspace lets the server's browser
  use. The owner shares the site on screen with the lock in the browser's bar (`web/lock.js`; LinkedIn refused, `REFUSED`).
  One file per site in the workspace's `runs/browser/` (cookies and page storage, as Playwright's storage state; readable
  by Swim's user only), with a `rev` and who changed it last (`by`): the desktop app sends what changed on the Mac and takes
  what the server's browser changed (`decide`: the Mac wins when both did). A sign-in page met by the server's browser is
  said on the lock and on the health line (`wanted`). Its routes (`routes/signins.py`) refuse every agent.
- `swim/rrule.py`, `swim/series.py`: events that repeat, as Google keeps them. A series is one event holding an RRULE
  (a subset of RFC 5545); its dates are worked out, and one becomes a record of its own when it fires or is edited. A change
  says which dates: `this`, `following` (splits the series) or `all`, the same for the owner and the agents.
- `swim/calendars.py`: the Calendar panel (`calendar` in `panels`, `docs/CALENDAR.md`): a week of the calendars a
  workspace takes (Google and Outlook, one entry of `PROVIDERS` each: Google's Composio tools, Microsoft Graph by Composio's
  proxy; the panel's chip "Connected") (per calendar whole, by rule or off, `calendars` in workspace.json; Zero takes every calendar), Swim's
  events (a series within the day folded to one line a day) and the due tasks. Google is the truth both ways: the week is
  read from Google's API when shown (`live`, kept 20 seconds) and the panel's changes are written to it at once (`create`,
  `change`, `delete`; drag to move, an empty hour to make one); a copy per account in Zero's `runs/calendars/` serves the
  rules and a calendar Google does not answer for. Calendar filters (records type `calfilter`) are
  learned as mail filters are: a step proposes, Python tests, the owner adds or dismisses in the panel. `web/calpanel.js`
  draws it: Monday first, one hour column per time zone the owner adds, the agenda beside. Its Agents view (a layer too) shows
  only the agents' events, every workspace's in Zero, each with who runs it and when it last ran (`_ran`, from the clock's ledger).
- `swim/rings.py`: notifications, the meetings that ring: a Google event the owner is invited to rings at its own reminders
  and always 2 minutes before, wherever the owner is (`GET /api/rings`); the next hours read live by the calendar routine.
  `web/rings.js` shows each above the message box, on the screensaver and as a Mac notification; a click opens the event
  in its workspace's Calendar (`cal:open`), Join opens the meeting in that workspace's projector browser.
- `swim/clock.py`: the clock. Every 30 seconds it fires the events that came due: an alert for the owner
  (`web/calendar.js` shows it and makes it a notification), a message and a turn for an agent. An agent's series runs
  apart (`apart` on the event, `_run`): each date in a light run thread that reports to the event's thread
  (`agent._report`, told at that thread's next turn, `_reported`), listed under it (`reports`, `threadUp`).
- `swim/habits.py`: habits, "when this Swim action happens, do that" (`docs/HABITS.md`). Each action is
  announced by `habits.happened` from where it is made (server routes, the end of a turn, the clock, the records
  gate, and the agent's shell commands through `gate.py did`). A habit is a record that runs a command, reminds
  the agent, asks it for a turn or alerts the owner. Only the owner turns one on: an agent proposes in a `habit` block. `web/habits.js` is its section
  of Preferences.
- `swim/mail.py`: mail in the Inbox, opt-in in projects. Zero shows what no other workspace takes, minus its OUT filters
  (`out` on a filter), proposed by a step from Filter out on a conversation and refined by the owner's comments. Fetches the ticked Gmail and Outlook accounts through
  Composio's API (no model), shows what a contact, a reply or an IN filter (records type `filter`) lets in,
  and has each new conversation read once after each fetch (mailread.py), a shared mailbox then placed by the router
  (routing.py). What a workspace is about (`about`: `mail_about`, its project.md, the other readers) seeds the mail manifest. The owner's
  comments on Filter out are read by every OUT proposal and compacted into lessons by a step when they grow (`runs/mail/lessons.json`).
  What was read on the service shows as read, and what the owner opens here is marked read there (Mark as unread too);
  archiving a conversation archives it there too.
  A reply written in a conversation (Reply, Reply all, a draft of the mailbox opened there) is kept in the mailbox's drafts as
  it is typed (the writer, `mwKeeper` in `web/mailwriter.js`, `mailwrite.keep`; before it `mailKeeper`, `mail.redraft`: each service's `keep_draft`, made once and written again by its id),
  saved at once when the owner leaves the page, a copy in the browser meanwhile; Send sends that draft, Discard deletes it.
  The Home list's panels are Zero's sort by priority (mailprio.py, from mailread.py's read): the first shows the threads, the rest only their mail,
  and the rail's unread count is the pressing panels'. `mail.panel` still reads Gmail's tabs (category labels; Outlook's
  Other; the owner's own labels), which the router reads.
  Each account's mail is kept once, in Zero's `runs/mail/accounts/<account>.json`, whichever workspaces tick it: fetched
  once (`mail.fetch`; the routine fetches an account when it is stale), read and archived once, as on the service. A
  workspace's box is the accounts it ticks put together (`_box`, shared: never change it; write through `_change`).
  The bodies are apart, in Zero's `runs/mail/bodies/<day>.json` (read them through `mail.body(m)`). A workspace's
  `runs/mail/box.json`, as kept before, is merged into its accounts' files when found (`_adopt`). Its `triage.json`
  (what the owner said does not belong there, the fetch's state), lessons and the messages kept whole stay in its own `runs/mail/`, never committed.
  Mail has its own lock (`mail.lock`), never `store.lock`: a fetch rewrites large files and keeps no thread waiting.
  The Inbox is kept while what it is made from does not change (`_made_from`: the stats of its accounts, the filters,
  People, routing, the workspaces); the rail and focus read it without waiting (`mail.ready`), made again in the background.
  `web/mail.js` draws the rows, the mail page and the Filter out modal. A message's attachments are previews (an image as itself, a PDF's first page, else its kind; `mailAtts`), fetched once from the mailbox (`mail.attachment`, `GET …/mail/attachment/<mk>/<n>`, sandboxed but a PDF) and opened by a click (`mailAttOpen`: the attachments modal, a carousel of the message's files, attachments.js; Cmd or Ctrl click, a local tab of the projector, as a file opened from a link, drawn from its `src`). The Home list asks only the panel on screen, a page of
  it at a time (`GET …/mail?panel=&limit=`, `more`; `limit=0` for the status alone).
- `swim/mailsearch.py`, `web/mailsearch.js`: mail search on par with Gmail's. The Inbox's box (`q`, `local`) searches the
  mail held at once: senders, recipients, subjects, starts and bodies, accents aside, with `from:`, `to:`, `subject:`,
  `has:attachment`, `is:unread`/`is:read` and `"phrases"` (any other operator is said, `unsupported`). Bodies: each day's
  file folded once and kept as bytes (`deep`, `_low`, LOW_MAX, newest days first), a word's offset naming its body
  (`_STARTS`, no parse); BUDGET seconds of days not kept per search, then `warm` in the background (off under pytest);
  each answer kept while the Inbox and the bodies stay the same. "Search all of Gmail" or Enter (`POST …/mail/search`,
  the owner's only, `remote`): the query as typed to each mailbox's own `search` (Gmail's `q`, Outlook's `$search`, one
  entry per class of mailboxes.SERVICES), metadata, one page of `mailboxes.FOUND`, kept KEEP seconds. A conversation it
  found that Swim does not hold is kept in memory (`_FOUND`) for the workspace that found it, and mail.py reads it as
  held (`_of`, `_mark`: opened, archived, marked, answered, drafted; Gmail's fetched whole as usual, Outlook's by
  `found`), never put in the 90-day box; `found` on the conversation. A Gmail link to old mail is fetched the same way
  (`lookup`, from `mail/find`). Zero sees every result; another workspace only those from a sender of its Inbox's
  conversations, else Zero.
- `swim/mailfolders.py`, `routes/mailfolders.py`, `web/mailfolders.js`: Sent and Drafts, two tabs at the right of the Messages
  tab's panels, after a divider (`mailFolderTabs`, hooked in `panelTabs`; the folder kept per workspace, `swim.folder.<wid>`).
  Asked of the mailbox only when opened, a page at a time (`PAGE`, one call per page and mailbox, no bodies: `sent_page`,
  `drafts_page` on Gmail and Outlook in mailboxes.py), kept `KEEP` seconds, one fetch at a time per account, dropped when a
  draft is saved, sent or discarded from Swim (`forget`, from the mail and compose routes); the routine never asks them. A held
  conversation of a shared account shows only where the Inbox puts it (`mail.reason`). A conversation Swim holds none of
  opens from its row all the same (`thread`, the fallback of `mail.conversation`, `_drafting`, `send`). A draft clicked
  (`open_draft`): a reply goes to its conversation's card, a new email to the Cmd+M sheet (`newMail(draft)`), saved or sent
  as that draft (`save_new`, `keep_new`); Discard is two clicks (`discard`). Saving, sending, discarding: the owner's only.
- `swim/mailread.py`: Zero reads each new mail once. Every account a workspace reads, after each fetch (`soon`, from
  `mail.fetch` and `mail.run`) and every 10 minutes (`routine`): each conversation of the last `DAYS` that is new, got a
  message, or is urgent for `STALE` hours (`due`) is read by one step on Haiku, `BATCH` at a time, `MOST` a pass (`judge`):
  its kind (`KINDS`: person, lead, cold, newsletter, transactional, notification), the workspaces it belongs to among
  those reading the account, its panel (mailprio.CATS), how sure, the "looking for" line it answers (solicit.py), why.
  It reads the mail manifest, `mail-manifest.md` in Zero's knowledge base (`manifest`, written once and a section added
  per new workspace by `ensure`, from `mail_about` or project.md): kinds, where mail goes, priority, workspaces, Lessons;
  the owner edits it. The goals of the week and the day and the readers' open tasks (`context`), who each sender is (in
  People and linked where, at a known domain, a stranger: `_who`). Python settles it (`_settle`): someone in People, at a
  domain someone in People writes from (`people.known_domains`, webmails `people.FREE` aside), or a conversation the
  owner wrote in is never cold; cold and newsletters go to no project and are `info`. Kept per account in Zero's
  `runs/mail/read/<account>.json`. Then (`run`) the solicitation policy acts on the kinds (`solicit.judge` reads them) and
  `routing.place` puts the ambiguous conversations where the read said. The owner's Fix (`told`, from `routing.fix`) and
  move to a panel (mailprio.move) are lessons in the manifest (`lesson`; a why sent after a move completes its line,
  `then`), folded into fewer past `LESSONS` (`compact`). No rule is learned; `redo` (at start) lets go of the old step's
  guesses so this read places them again. Background work off under pytest: tests fake `judge`.
- `swim/codes.py`, `web/codes.js`: verification codes. A sign-in code, a one-time password or a confirmation code that a
  service sent to any mailbox some workspace reads shows in a small card at the top of Swim (and in the quick bar), whatever
  workspace is on screen, and on the phone (`web/m/`, a quick look each time the owner comes back to Swim): who sent it
  (name, site, address), the code, a click copies it. A sign-in link ("magic link") too,
  copied and never opened (`link`; `links` reads it from the HTML before it becomes text, `_signin` in mailboxes.py on what a
  fetch or a quick look brings, taken off by `mail.fetch` before the mail is kept). No model: `find`, a pattern match
  (a code word, a code near `code`, no mailing list nor promotion, no year nor amount), on what `mail.fetch` brings (`take`)
  and on a quick look (`watch`: every `EVERY` seconds for `WATCH`, each mailbox's last minutes in one call, `recent` on each
  service), started when the quick bar opens or the projector's browser lands on a sign-in page (`codesNear`). Kept in
  memory only, `LIFE` seconds from its mail, or until copied or dismissed. Agents are refused every route (`routes/codes.py`).
- `swim/mailprio.py`: the Inbox's panels by priority, in place of the mailbox's tabs (which `mail.panel` still reads, for
  routing): Urgent & important, Urgent, Important, Delegate, Information, Invoices, and Other (`CATS`, `OTHER`). The panel
  is mailread.py's (`sorted_` lays `mailread.panels` under the owner's moves; `panel_of` holds a read while it read the
  row's last message, a move while no message came). The owner's move (`POST …/mail/<ck>/prio`, the owner's
  only; "Move to" on the conversation, `mailPrio` in `web/mail.js`) stays until a message comes and is a lesson in the
  mail manifest. The route lays the panel over the Inbox's rows; the rail counts the
  unread of `TOP` (`unread`). The moves are kept in the workspace's `runs/mail/prio.json`.
  A workspace's home is in tabs (`INBOX_VIEWS` in `web/inbox.js`): Dashboard, Home (the threads of the owner's list while today has goals, goallink.py, else what waits on the owner; the projects,
  For you and the alerts, `needsYou`), Threads (every thread), Messages (the mail by its panels, `panelMail`), Archived, History.
  The Home list's top, "For you" (`inboxRows` in `web/inbox.js`), is who waits on whom: a person who wrote last
  (`mail.person`: not the owner, a list, nor a machine's address, `MACHINE`) sorted urgent or important or in focus
  (`attention`: `attn` "you" on the row, in the first panel from every panel), then the same with a reply ready, then a
  thread that asks the owner something this week (`forYou`: not a tool refused, `why` lock, nor Noctambulist's, `nightly`).
  A machine's urgent mail is an "alert", folded apart under it, the same one once. Focus is no section: it ranks within.
- `swim/mailbatch.py`, `swim/mailsnooze.py`, `routes/mailbatch.py`, `web/mailtriage.js`: mail triaged from the list, as in Gmail. On a mail row
  (hover or focus) Archive, Mark read/unread and Snooze in place of its time; a checkbox selects (Shift a range) and a bar acts on the
  selection (Archive, read, unread, Snooze, Move to a panel). Shown at once, put back with the error when refused, an Undo toast. One
  call for the lot (`POST …/mail/batch`, the owner's only): grouped by account, one service call each where it takes many (Gmail's
  batchModify, `archive_many`/`mark_many` in mailboxes.py), the account file written once (`mail._mark`); a move writes prio.json once
  and one lesson. Snooze is Swim's alone, never Gmail's: `runs/mail/snooze.json` per workspace ({until, last}); laid over the rows
  (`mailsnooze.laid`, from `mail._made` and `_ready`, never in the sort), kept while the rows, the file and the count of snoozes come due
  (`stamp`, a bisect) stay the same. Snoozed rows leave every list, the rail's count and focus (`mail.inbox(snoozed=True)` gives them
  all); back at its time first and in For you (`snoozed.back`), at once on a new message; done when opened or archived. The Snoozed
  tab (`panel=snoozed`) lists them with Unsnooze; the conversation page has Snooze beside Archive (`mailSnoozeButton`).
- `swim/mailrules.py`: the mail rules, every workspace's IN filters listed in Zero's Preferences → Mail & calls (`every`),
  `edit` the owner's change, tested on the mail held (`test`: agrees with every placement before, not most mail) and
  refused with why. A rule's "caught N conversations" opens them in a modal (`caught`, `mrShow` in `web/mailrules.js`).
  Routes in `routes/mailrules.py` (the owner's; Zero's agent reads). Zero learned rules by itself once (one per cold
  sender): gone, and those it made (`created.by` "Zero", `MAKER`) are deleted at start (`purge`).
- `swim/solicit.py`: the solicitation policy, the one thing that acts on the owner's mailbox by itself, off until the owner
  ticks a mailbox in Zero's Preferences → Mail & calls (`turn`). Each workspace has "looking for" lines (`<ws>/.swim/solicit.json`,
  each ending on `until` or with its backlog `task`, `alive`), edited in its Preferences. After each read (`run`, from
  `mailread.run`), from a playhead never before the day it was turned on, the mail of strangers (`_strangers`: not in People, not
  written to per directory.py, not in a conversation the owner wrote in, not kept) is sorted once per sender from Zero's read of its mail (`judge`, mailread.py:
  transactional, lead, newsletter, cold, unsure, a confidence and the line it answers; a sender at a known domain is no stranger); Python does the rest (`_act`): under `SURE`
  the owner is asked (Solicitation / Not a solicitation, `answer`); a line answered lets the sender in with an IN filter there,
  turned off when the line ends; a newsletter is listed during the `TRIAL`, then unsubscribed by RFC 8058 one-click only
  (`one_click`, `unsubscribe`: one POST, https, a public host, no redirect); a cold email is marked as spam only when the service's
  contacts could be read (`contact` on each service of mailboxes.py) and it is not in them, else listed. Never deleted, cold mail
  never unsubscribed. Kept in Zero's `runs/solicit/state.json` with a log (`undo` a spam, `keep` a sender), its routes the owner's
  for every change (`routes/solicit.py`); `web/solicit.js` draws it. Mail only, never a chat channel.
- `swim/h2h.py`: H2H, human to human: how far a workspace's agent goes in the owner's name toward people, the second
  slider of Preferences → Agents beside Tools (`web/sliders.js`: `notches`, a radio group drawn as a track; Tools is the
  permission modes in four notches, Careful, Balanced, Broad, Free, `store.TOOL_NOTCHES`; "plan" and "default" are from
  before it and stay until the owner picks a notch). `LEVELS` off, drafts, routine, auto; only `BUILT` (off, drafts) can be
  chosen (`h2h` and `h2h_since` in workspace.json, set by `turn`, the owner's only; not in Zero). At Drafts, after each
  fetch of a mailbox the workspace reads (`soon`, from `mail.fetch`), a pass (`run`): the conversations of its Inbox's
  Primary panel, mail only, whose last message came since it was turned on from someone linked to this workspace in People,
  not looked at before (`seen`, by message, in its `runs/h2h.json`) and not answered by the owner since; one step on Haiku
  says which call for a reply (`judge`); each one sets off the habits (`mail.waiting`) and gets a turn of the workspace's
  Main in the thread about that conversation (the one there is, else a new one; `brief`: the reply as an email block,
  never sent), `PER_HOUR` at most. A turn that ends with an email card makes it ready (`ended`, from `agent._finish`;
  `h2h` on the thread) until the card is sent or saved (`gone`, from compose.py) or the thread archived: `ready` lists
  them (`GET /api/h2h/ready`, the owner's), `web/h2h.js` notifies once ("Reply ready for …", a click opens the thread) and
  the lists mark them (`readyTag`: `draft` on an Inbox row, which then opens the thread; `reply_ready` on a thread's row,
  on the phone too). Nothing is ever sent by it. Background work off under pytest.
- `swim/mailsort.py`: the Inbox sorted (`mail.sort`) in worker processes, one per core to spare and two at most (`cores`, `MOST`), each workspace
  always on the same one, at a lower priority: a sort never holds the server's interpreter. A worker ends once its server is
  gone (`_orphan`). On once the server starts it;
  a test or a script sorts in its own process. Large answers skip FastAPI's per-value walk (`routes/common.fast`).
- `swim/mailwatch.py`, `web/mailwatch.js`: the mail watch, mail in about a minute. Each account a workspace reads gets a
  cheap look (`changed(account, state)` on each class of mailboxes.SERVICES: Gmail's history from the historyId kept, one
  call, ~0.3 s; Outlook's inbox counts), every `FAST` seconds while the owner is on Swim (the screen ping), `SLOW` after
  `AWAY`, none after `GONE` (mail.routine's 15-minute fetch stays the fallback); a failed look waits twice as long each
  time. Mail came: `mail.fetch` from the last fetch (`margin`, not an hour; `reads` False where the look says what was read,
  `MOVES`). Read, unread or archived in Gmail: set on the messages held with no fetch (`apply`; nothing written when it shows
  so already, an `owed` one kept). State in memory only. Off under pytest. A conversation on screen takes in its new
  messages without a reload (`mailLive`, from `tick` in app.js; every 15 s at most, only on a change that is no thread's).
- `swim/mailboxes.py`: the services mail is fetched from (Gmail, Outlook, a web session as `Session`), one class each
  in `SERVICES`, read through Composio's API. mail.py keeps and sorts what they bring.
- `swim/sessions.py`: web sessions, services read through a sign-in in the desktop app's browser where no API reaches
  (LinkedIn's, X's and Instagram's messages, each asked as the site's own page asks; Messenger's 1:1 chats on Facebook's session, end-to-end
  encrypted, read from the page as drawn, an unread chat never opened so no "Seen" goes, a reply opened in the owner's browser with its text on the clipboard). Each workspace has its own browser profile. Zero's are apps like the others: a button in
  Settings → Apps (`WEB_PICKS`), listed with the accounts (`sessions.accounts`), ticked under Apps in Preferences
  (`web:<service>:zero` in `accounts`); one signed in to in another workspace stays its own (`web/sessions.js`). Read once, where
  signed in, kept in that workspace's `runs/sessions/`. A push that brought the same as the last look fetches no Inbox (`push`
  says `changed`); the plans the desktop app asks every minute (`sessions.plan`, `signins.plan`) read kept heads and folders, by paths made from the workspace list. `desktop/sessions.js` does the reading and copies granted cookies,
  one reader per service in `desktop/readers/`, paced. WhatsApp is a local one (`local` in `SERVICES`): no sign-in nor browser, `desktop/readers/whatsapp.js`
  reads WhatsApp Desktop's own database on the Mac (ChatStorage.sqlite, with the Mac's `sqlite3`, read-only), in Zero only and once
  switched on; a reply opens WhatsApp at its chat with the text typed in (`whatsapp://send`), and the owner presses Enter. The Inbox shows them as mail (`mail.Session`). Replies are drafts (the
  owner's or an agent's) until the owner confirms Send; the desktop app sends the outbox at its next look.
- `swim/health.py`: the connections a service refuses (an account expired, a key refused, a sign-in lost), kept per account
  by the routine that met it (`health.watch` around mail's and calls' fetches; the desktop app's word for a sign-in) and cleared by
  its next call that goes well. A network that is down (`composio.Offline`) is not kept. `web/health.js` draws them as one line
  above a workspace's pages, each with its logo; a click goes to Settings → Apps, or to the workspace's Preferences for its own sign-in. The machine too: a process the kernel of a Swim server stopped for lack of memory (`memory`, from the server's memory watch, `$SWIM_HOME/memory.json`), said in every workspace until the owner dismisses it.
- `swim/routing.py`: which workspaces a conversation of a shared account (a mailbox ticked in several, or Zero's session
  granted to others) goes to: their filters, then the contact rule (someone linked to one of them), then Zero's read (mailread.py) for what is
  ambiguous, and for recent mail from someone unknown (`stranger`: Primary, the last `RECENT` days) (its `why` kept); the owner's Right or Fix wins, and is a lesson in the mail manifest (`mailread.told`). Zero takes all the others leave, but for its OUT filters; mail.reason asks it.
  A conversation's page says why it is in each workspace (`where`: `shown`, the rule itself when one placed it) and Fix is one click: a chip per
  workspace that reads the account, on where it shows (`at`), toggled at once (`mailPlaced` in `web/mail.js`); beside them, "Another workspace…" lists the workspaces that do not read it (`others`), and picking one ticks the account there first (`grant` on the route, through access.py), once the owner confirms.
- `swim/chats.py`: chat channels (a web session of Zero's granted to projects: LinkedIn's messages, WhatsApp), placed
  message by message by one step alone, no filter nor contact rule (routing.py hands them over: `place`, `fix`, `where`,
  `reason`). The step reads the new messages (the NEW last of each conversation; older ones not seen stay in Zero) with the
  few before them, what each workspace is about and People's links as context, and says per message the projects or none,
  and why; it may join an earlier message to an exchange. Kept per message in Zero's `runs/routing/<service>-chats.json`.
  A project sees only its span (`only`): the Inbox row, the conversation page (`whole`, read from the session, never
  copied), a message, a `swim:mail/` pointer, intake. Zero sees all, and its Inbox shows what no project took. Right/Fix
  sets the latest exchange (`_last_run`); `mail.candidates` learns no filter from a chat. No step when no project reads it.
- `swim/weekly.py`: each person's week of exchanges, one or two lines in their People timeline (source `week`), written by
  a step, one entry of `CHANNELS` per channel: LinkedIn, mail, recorded calls.
- `swim/calls.py`: recorded calls (Granola first; one entry of `PROVIDERS` per recorder). A recorder is personal:
  connected once, read by Zero, ticked nowhere. Every 15 minutes each call that settled opens a thread in Zero, shown as the call's chat cleaned up
  (fillers and nods out by rules, `calls.clean`, then tidied, its speakers named and its misheard words put back by one step, `calls.polish`, which
  marks the words it could not settle for Zero's Main to ask about (`calls.fix`, `routes/calls.py`), and
  linked to People when found once; `web/calls.js` draws it), whose Main logs it in People
  and starts a thread in each project it concerns. Kept in Zero's `runs/calls/`, never committed.
- `swim/callroutes.py`: call routes (records type `route`, kept in Zero), learned like mail filters: the owner says
  Right or Fix on where a call went, a step proposes a route, Python tests it on the calls sorted before, the owner
  adds it, or edits its conditions (`edit`, tested the same, kept with why when it fails), asks for another in words (`revise`),
  or talks it over with Zero's Main in a thread; one kept is edited the same in Zero's Preferences (`check` tries it on the sorted calls). Routes apply before Zero's Main reads a call; one that keeps it in Zero saves the turn. Drawn by `web/calls.js`.
- `swim/actions.py`: the `actions` block's changes (a task, a change to a task already there: status, note, due, parent,
  blockers, or merged `into` another; an event, a person linked), applied one click each, always as the owner's (an agent
  cannot apply its own: the route refuses it); one entry of `KINDS` per kind. Every suggestion an agent makes for the owner
  comes this way, never as prose: each item shows its default (`do:`, the verb of its button), Discuss (the item put in the
  message box, `data-discuss` in `web/blocks.js`, on the phone too) and Skip. A knowledge edit is still applied for older replies, but agents no longer propose one: they
  add pointers to the index themselves (sources.py). `web/actions.js` draws the card.
- `swim/sources.py`: sources and the pointers to them. Swim keeps no copy of what a source says, only that it says
  something about a subject, and where: a markdown link to a passage, `swim:call/<id>#12-18`, `swim:thread/<ws>/<id>#4-6`,
  `swim:mail/<ws>/<key>#2`, `swim:doc/<ws>/<path>`. The index is those pointers: `knowledge/index/<subject>.md` in a
  workspace, `cite` on each interaction in People. `GET /api/ws/<id>/source?ref=` gives a passage (`routes/sources.py`), to an
  agent before it cites or decides, and to the owner from a click (`web/sources.js`). A summary (portrait.py) is a cache, written
  from the passages. A workspace reads its own sources and the calls sent to it; Zero reads all. Standard library only.
- `swim/links.py`: links (`docs/LINKS.md`). Every Swim thing has an address (`swim:<record type>/<ws>/<id>`, `swim:person/<id>`,
  beside sources.py's pointers; `parse`, `norm`, `uri`), and `GET /api/ws/<id>/links?of=` (`routes/links.py`) says what it links
  to and what links to it, one hop, addresses with a title and a date. Links are read from the fields records already hold
  (`FIELDS`: parent, origin, invoice…; `people`; `source`), the Swim addresses in a note or a knowledge document, interactions
  (`with`), index pages (`about`), a thread's `origin`, and `refs`: a list on every record type (`records.Linked`) and on a person,
  `{href, rel, title, at, by}` as RFC 8288's links, checked by `check_refs` (rels in `WRITABLE` only, none repeating a field).
  Kept per file with its stat in `runs/links.json`, read again only when the file changed; never written twice. A workspace sees
  its own things, the calls sent to it and people; Zero all. `broken` gives Noctambulist the refs that lead nowhere.
  `web/links.js` draws "Linked to" and "Mentioned in" (`linksDraw`, `linksSheet`) on a task, a person, an invoice, a payment, a filing.
- `swim/noctambulist.py`: Noctambulist (one who walks about at night; a "dream" in other agents), each night (5:00, or on waking after it), what a workspace knows tidied, as an agent's memory does
  while it sleeps. First, with no model, the threads resolved (`suggest_archive`) and untouched for 7 days are archived as the
  owner's button does (`tidy.archived`), unless something waits there, their work is not merged (told once) or the owner said Keep
  (`keep`, lifted by a new message; the lists show the days left, `archives_in`, with Keep). Then, when something came in, one
  turn of its Main in its "Noctambulist" thread: the new messages, documents and broken pointers, to point to from the index; the
  backlog brought up to date where the Backlog panel is on (done, merged, grouped, blockers; never deleted); People checked where
  the workspace reaches them, with the pairs that may be one person in Zero. Nothing new, no turn. A workspace's first pass
  converts the notes written before pointers (in Zero, People's too). Was the nightly index, then Noctiluca: its state and thread carry over.
- `swim/friction.py`: friction, where the agents' work rubbed, for Noctambulist to learn from across threads (no thread's
  agent sees the others). Noted as it happens, with no model (`note`, into `runs/friction.json`, `KEEP` days, a pointer and a
  few words each): a tool the owner refused (`permissions.answer`), a failed check or a stall (`agent._finish`), an error
  that does not pass (`agent._failed`); the owner's messages that read as a correction are found at night (`corrections`,
  `CORRECTION`, candidates only). `gather` gives the last `WINDOW` days, what is new since the last pass marked (`friction`
  in Noctambulist's state); nothing new, or one thread only: nothing. Its section of the night's message (`brief`) asks
  for what repeats in two threads or more, proposed as actions with a count and passages: a `principle`, a task for a
  defect, or a `lesson` (actions.py: a line of a specialist's cheatsheet, `agent:`, or under a skill's "Lessons", `skill:`;
  `agents.teach` writes and commits it, kept as a lesson so the agent's page undoes it). Standard library only.
- `swim/kbhistory.py`, `routes/kbhistory.py`, `web/kbhistory.js`: the history of the knowledge base and the principles. A
  workspace's `.swim/` is its own git repository, so their changes were always kept, but swept into the next commit about
  anything. Now `store.commit` leaves them out of its sweep (`store.VERSIONED`): a write through Swim commits its file alone
  (`store._versioned`, with the thread an agent's call came from or an action card was in; the owner's editor save,
  `files._commit`), and what a turn edited in place is committed when it ends with a `Thread:` trailer (`stamp`, first thing
  in `agent._finish`; two turns ending close together: the first takes what both edited so far). `history` (one file, the
  principles, or all of `knowledge`), `change` (a diff), `undo` (that path only, as `agents.undo`; a removed file comes
  back): `GET …/kb-history?of=&sha=`, `POST …/kb-history/undo` (the owner's only). The History button on a knowledge
  file, on Knowledge's first page and on the Principles tab opens it (`kbHistory`). Never published: `.swim/` is not in
  the code's git, and `private/publish.py` refuses a release that holds a path under it (`STATE`). Standard library only.
- `swim/steps.py`: steps, where a model has to return typed data. A step is a DSPy signature, and its
  model call is one Claude Code run with every tool off. History is the first to use it. Imports DSPy only when a step runs.
- `docs/ROUTINES.md`, `docs/CALENDAR.md`: thinking, the calendar's first steps built. Routines are Swim's system automations;
  the calendar holds what the owner or an agent schedules for someone.
- `swim/briefing.py`: the briefing, what is going on in every workspace in one call (`GET /api/briefing?since=&ws=&days=&format=text`,
  `routes/briefing.py`): threads running, waiting on the owner and for what, finished and archived since, focus, history digests,
  tasks due, events coming, unread mail in focus. Made from the caches, no model call. Zero's Main is told to answer "what
  happened today?" from it (`agent.projects`), and may post in a project's thread for the owner (signed `FROM_ZERO`); any other
  agent gets its own workspace only.
- `swim/dashboard.py`: Zero's home, above its threads: per workspace over a period, the owner's screen time (the web app
  says once a minute which workspace is on screen while the owner is there; kept in Zero's `.swim/screen/`, out of git)
  and the agents' working time (from the threads' replies), cut into cells, and what each holds. `web/dashboard.js` draws it as a Game of Life board.
- `swim/guardian.py`: the guardian, one per workspace, off until turned on in its Preferences (`guardian` in workspace.json).
  It steps in when the owner stays past the hours a day they allow, or comes outside the days and hours they keep, says why
  they turned it on, and nudges them to leave. A snooze needs what has to be done first; it is quoted back, and the agents
  read it each turn. Checked on the screen ping and after each message; snoozes in Zero's `.swim/guardian/`, out of git.
  `web/guardian.js` draws it, and its own tab in Preferences (beside General and the Danger zone). Only the owner answers it.
- `swim/day.py`: the owner's day, intentionality and accountability (`accountability` in Zero's workspace.json, set in the
  Guardian tab of Settings, global). The morning box: on the days picked, a full screen asks for the day's goals, one a line
  (`#slug` its workspace, `+` a task of a backlog matched by title or a new one, `@` someone of People), and comes back every
  `again` minutes after a skip. The day is a record of Zero (`day`: goals and check-ins); each goal is tied to a task due today.
  At :55 of each hour, while the owner is here and the day is not wrapped, a take-over shows the list (closable after `hold` seconds) and keeps the answer as a
  check-in, beside what Swim found out by itself (`progress`: task done, thread running or merged, mail sent to the person).
  From the `evening` hour, the evening review reads the day back and asks, for each open goal, whether it goes on to the next
  day the goals are asked for (its task due then, its line waiting in that morning box: `waiting`) or is let go (its task
  back in the backlog with no due day), or is postponed; kept as `review` on the day, which wraps it (Wrap my day; Keep working puts the sheet off for the day, `working`): what is not postponed nor abandoned goes on to the next day, and no take-over nor voice comes after. A day never reviewed asks the next
  day: "My day" lists every task past its due day (`unfinished`), to put back on today, postpone or delete. A task postponed
  has no due day and counts the times it was put off (`postponed` on the task): it waits at the bottom of "My day" with its
  count (`day.postponed`) until put back or deleted. The week's goals are a record of Zero too (`week`, the ISO week; written
  on "My day" or in the week's first morning box): a line names the one it is under with `*`, the day's list is grouped by them.
  The guardian speaks when the list stalls or the screen time drifts past `drift` % elsewhere: once an hour at most, never in
  a meeting; one step on Haiku writes the words from the owner's `words`, the page says them with the system's voice
  (speechSynthesis). Zero's Main reads the day each turn (`for_agent`). What was shown and said is kept out of git in Zero's
  `.swim/day/`. `web/day.js` draws it all, and "My day" (`#/day`), alone without the rail (`body.solo`), for a window of its own.
  Two kinds of goal (`kind` on a goal): an action, or a waiting item (a line starting with `attente` or `waiting`, case and
  accents aside, `_waiting_word`; or a click on My day, `set_kind`): its task blocked, out of the day's score and the evening
  review, shown apart (My day, the logo's hover); `since` the day it started; carried by itself (a day's first goals copy the last
  day's open ones, `_new_day`; `waiting_items` reads them before); every `NUDGE_EVERY` days its nudge is a line of the
  morning box, "Relancer @x : …" or "Nudge @x about …" by its `word` (`nudges`, `nudged` set when the box is answered).
  Freestyle today (`freestyle` on the day, `day.freestyle`): `look` answers nothing that day; the settings' days stay.
  The stats (`stats`, no model; `GET /api/day/stats`, shown only in the modal the Stats button of My day and the take-over
  opens, `dayStatsOpen`): the last 30 days and this week from the day records, each day complete, partial, missed (a
  working day with no goals), free or off; a day counted once over (today once complete or free); the goals done a day, the
  threads and agent turns a goal; per week, the todos that served each goal of the week (`served`). No streak anywhere.
  Every day a fresh start: nothing is filled into the morning box. What is open from before (`carried`, always given,
  less what today took; `unfinished`; the nudges) is one list to pick from, one click each (`dayBefore`), on the morning box
  and My day; after a working day with no goals or a freestyle one, the box says "A new day." (`fresh`).
  The take-over at :55 shows only the goals, those that moved today first (`dayMoving`), each with its threads and
  turns and its `progress` (subtasks done out of all too), and the check-in's box.
  Each goal lists the threads that work on its task (`threads`: its `thread`, `origin`, the plans with a step under it,
  else one hop of links.py) and the agent's turns in each that day (`_turns`, read whole only when the thread's head
  moved), in `view` only, never in `look`.
  `web/daypeek.js`: the goals at a glance. Hovering Swim's logo in the bar shows the week's goals and today's; hovering the
  workspace's name, only that workspace's (a week's goal by the workspace its `#` names, `workspace` in `week_view`). A
  goal's `#workspace` is a chip in its colour (`dayMarks`). Ctrl+T (Alt+T off a Mac) opens the take-over of the hour, asked:
  no countdown, not counted as the hour's (`dayHour('', 0)`).
- `swim/rename.py`: a workspace's slug (its id) renamed from its Danger zone. The new slug waits in config.json
  (`rename`) and is applied when Swim starts, before anything else runs: config, workspace.json, threads, records,
  terminals, and what Zero keeps (started threads, people, interactions, screen time, guardian). Waits while a thread runs.
  Anything new that stores a workspace id must be added there.
- `swim/history.py`: history, a workspace's changelog. Archiving a thread writes its entry,
  `.swim/history/<thread id>.md`: what the thread decided and did, and what it ruled out (a cause or an approach checked and
  found wrong, with what showed it: a later thread does not start there again; in a carried brief too, branchoff.py), compressed by one step in the background.
  A routine then compacts each past day, week, month and year into a few lines, in `.swim/history/digests/`.
- `swim/tidy.py`: each night (4:00, or on waking after it), one step reads every thread at rest whose last word is the
  agent's and says whether it looks finished; if so it gets `suggest_archive`, as when the agent ends with an archive
  block. The threads panel and the Home list then show an Archive button on the line, on hover. The owner archives; Tidy never does.
  It also gives back what an archived thread holds in git (`tidy.release`, `store.release`): its worktree and its branch are
  removed once its work is all merged, no sub-thread merges into it and no terminal runs there; on archiving, then for the
  rest when Swim starts and each night (`sweep`). A reply makes both again (`store.thread_dir`).
- `swim/focus.py`: focus, every hour per workspace: one step on Haiku reads the recent threads and mail conversations and
  picks the few to keep in focus (worked on lately, answered after the owner wrote, critical: unpaid, failing), each with why.
  Skipped when nothing it reads changed. Kept in `.swim/runs/focus.json`. The rail's number shows their count in bold
  (top right; or else the unread threads and mail, light; the threads' state top left); the Home list shows them first.
- `web/figures.js`: an agent's drawings in its reply: an `svg` block (cleaned: no scripts, styles or outside addresses; its ids
  made its own) or a `mindmap` block (an indented list, laid out here), drawn by `md` in the page's colours, one entry of
  `FIGURES` per kind. Enlarge keeps it as a projection of the thread (`projector.figure`, the same drawing once) and opens it.
- `swim/richtext.py`: the email card's style bar (`emBar` in `web/compose.js`) writes Markdown (bold, italic, link, lists) into the text; `rich` makes it HTML when a new mail is sent or drafted (Gmail, Outlook), plain text when there is none. The writer's HTML
  (below) goes through `clean` (a few tags, a link's https/mailto address, an image by its upload's ref; never a script, a
  style or an outside image) and `plain` (its text part), in `mime.build` (`html_body`, `quote`).
- `swim/mailwrite.py`, `routes/mailwrite.py`, `web/mailwriter.js`: the writer, mail written as in Gmail: one component
  (`mailWriter`) for Reply, Reply all, Forward and a draft opened again on a conversation's page (`mwReplyWire`,
  `mwDraftEdit`, hooked from `mailReplyWire` and `mailDraftEdit` in `web/mail.js`) and the Cmd+M sheet (newmail.js). Rich
  text as it reads, kept as HTML (contenteditable; Cmd+B/I/U/K, lists, quote, heading; a paste keeps simple formatting,
  `mwClean`); To, Cc, Bcc as chips suggested from `contacts` (who the owner wrote to, directory.py, then People; made once
  per workspace and kept `CONTACTS_KEPT`, loaded once by the page and filtered there); the mailbox's signature under the
  text and taken off for one mail (`sig`; Gmail's own through `Gmail.sender`, kept `SENDER_KEPT` per account; the owner's
  per mailbox in Preferences → Mail & calls, `own_signature`, which Outlook needs and wins for Gmail); the last message
  quoted under a reply behind "•••" (`quote`); files and images pasted in place (uploads refs, `_files`, 25 MB said
  first; a chip opens the file in the attachments modal; a text that speaks of a file with none attached, `mwForgot`, is said
  and holds Send once); Send counts down 10 s with Undo, Cmd+Enter. A reply is kept in the mailbox's drafts as typed (`mwKeeper`, one
  save per pause, as mailKeeper did) and sent from there as HTML (`keep`, `POST …/writer/<ck>/keep`); a forward goes by the
  mailbox's forward, its note as text, no file. AI on the owner's click only, one Haiku step each: a selection's bar
  (`mwSelAi`: Improve, Shorter, formal, friendly, spelling, Translate, an instruction; replaced in place, Undo/⌘Z) and Draft a
  reply (`draft`, from a line of what to say and a few of the owner's replies to that person; a conversation about meeting, `SCHEDULING`, adds the owner's free times, worked out in Python from the calendars, `free`); both on LinkedIn and
  WhatsApp's plain box too (`mwChatAi`). The reply H2H prepared opens in the writer (`prepared`), and is marked sent from it
  (`_prepared`, compose._done). Routes under `/writer/` (`/mail/<ck>` takes any word), the owner's but the mailboxes.
- `swim/compose.py`: an `email` block, a mail an agent wrote for the owner (header lines, a blank line, the body), kept on
  the message (`emails`). `web/compose.js` draws it as a card edited in place (edits kept in the browser until it goes); the
  owner saves it as a draft in a mailbox or sends it (`POST …/emails`, never an agent), through mail.py's services
  (`compose`, `draft`; a `reply:` goes into its conversation).
  Files go along (`attach:` paths, `![alt](path)` lines in the body for images shown in place), read from the workspace's
  uploads and knowledge base only (`compose.resolve`, kept by ref, `files`); such an email goes as one MIME message built
  by `swim/mime.py` (standard library) through the mailbox's own API by Composio's proxy (`out` on each service of mailboxes.py),
  the card listing the attachments, drawing the images and warning when the text speaks of a file and none goes. A reply
  with files goes into its conversation (`mail.send` with `files`: Gmail answers the Message-ID and names the thread in a
  multipart upload; Outlook makes Graph's reply-all draft). Outlook's draft is made first, a file too large for its 4 MB
  message put on it after (under 3 MB in one call, from 3 MB by an upload session, `_attach`), then sent. The owner's own
  new email (Cmd+M, `web/newmail.js`) takes files too, uploaded from the sheet and sent by their `uploads/` ref.
- `swim/shop.py`, `web/shop.js`: `product` blocks, things to buy an agent found, one block each, grouped by the title after the
  block's name. The agent writes the facts as it read them (price, size, link, rating, delivery, `seen`: when and where the price
  was read, never live); Swim works out the rest in Python (the amount and currency, the size in grams, millilitres or units, the
  price per 100 g, 100 ml or unit, the best value of each group among those measured alike, the delivery day, an Amazon link's
  ASIN and domain). Kept on the message as `products`. A group of one is a card; several are a comparison, sorted in the page and
  chosen from (a decision card, slot `shop<n>` in held.js). Open and Add to cart (Amazon's own `gp/aws/cart/add.html` address,
  several picks in one cart) go to the workspace's browser, where the owner's synced cookies sign them in (`openBrowser`).
- `web/post.js`: a `post` block, a text an agent wrote for the owner to publish (a LinkedIn post, a tweet), its site after the
  block's name: md() draws it as a card whose plain text is edited in place (kept in the browser by the text as written), copied, with its length against the site's limit (`POST_MAX`).
- `web/newmail.js`: Cmd+M, a sheet holding the writer (mailwriter.js) for a new email the owner writes themselves, no thread (`compose.write`, `POST /api/ws/<id>/emails`, never an agent's). Also Cmd+N (new thread), Cmd+P (projector), Cmd+Shift+P (browser tab), in `web/shortcuts.js`.
- `swim/cards.py`: more cards of a reply: `event` (put on the calendar as edited: the owner's Google Calendar when the workspace ticks one, `google`, else Swim's) and `person` (added to People or linked,
  with who People may have already, `known`), applied by the owner's click (`POST …/cards`); `compare` (a table to sort and
  pick from, drawn as an A2UI surface, surfaces.py) and `revise` (a text before and after, each change accepted or turned down), answered as a message.
  `web/cards.js` draws them. A `message` block is an email block that answers a LinkedIn conversation (`compose.channel`).
  A `chart` block (CSV) is a figure, drawn by `web/figures.js`.
- `web/m/`: the phone app, at `/m` (`routes/mobile.py`; the desktop page sends a phone there): Home (⌘K to the quick bar, a big voice button, the box, the threads of the last three hours, five at most) and the
  last chat with Zero (`#/chat`); Home's list is Zero's own threads. Every workspace's lists in three tabs, each searched and
  narrowed by workspace and time: Threads (the owner's with the agents, `GET /api/mobile`, the owner's only), Messages (the mail
  above Information and the last days' unsorted, every workspace's once, `GET /api/mobile/mail`; a conversation read and answered
  at `#/w/<ws>/m/<key>`, drawn by mail.js) and Agents (background threads and Noctambulist's, `byAgents`), a thread read, answered and its cards tapped, a new
  thread anywhere, with the workspace's main agent or one of its specialists where it has some (`whoPick`, as the desktop's `agentPicker`). A thread's top bar stays while it scrolls: its title, who it is with (the agent; the correspondent of a
  thread about a mail, `mail_with`), its count of messages, and Archive (`headSub`, `headArchive`). `index.html` loads the desktop page's renderers (thread.js, blocks.js, cards…) less the dock, rail and
  projector panel, then `mobile.js`, which draws its own pages and defines `thread()` and `load()` again for them. A PWA:
  `manifest.json`, icons, `sw.js` keeps the shell only (where the page is served over HTTPS). The composer's `#voiceslot` holds
  voice.js's Talk button (`voiceComposer`, defined again in mobile.js), in a thread and in Zero's chat.
  `awake.js` keeps the phone's screen on while the owner uses it (Screen Wake Lock: a touch in the last 2 minutes, a voice
  session, or the agent of the thread on screen at work, up to 10 minutes after the last touch); HTTPS only.
- `swim/surfaces.py`: surfaces, an interface an agent draws in its reply for the owner to fill in and answer (a form, a date,
  a slider, tabs), as A2UI (a2ui.org, protocol v1.0, the basic catalog). The agent writes `<a2ui>…</a2ui>` in A2UI's Express
  notation, each tag alone on its line; A2UI's own agent SDK (`a2ui-agent-sdk`, imported only then: it takes two seconds)
  compiles and checks each block, kept on the message as the protocol's messages (`surfaces`), or with why it was refused.
  `web/a2ui.js` leaves an empty card that A2UI's own renderer fills (`web/vendor/a2ui.js`, `@a2ui/lit` and
  `@a2ui/web_core` in one committed file built by `web-build/`, loaded when the first surface shows), in the page's
  colours (`a2ui.css`); a button's action comes back to the agent as a message. The prompt says one line; the notation is
  the SDK's own text, in the `a2ui` skill every run gets (`surfaces.skill`, `agents.builtin`), written again when the SDK changes.
  Two of Swim's own blocks are drawn as surfaces too, `questions` and `compare`: the agent writes them as before, a few
  lines each, and `SURFACE_OF` in `web/a2ui.js` makes each one's A2UI messages when it is drawn and says what its actions
  mean (a comparison's sort changes its data and is sent to nobody). Another block moves to A2UI by getting an entry there.
  The basic catalog draws in the page itself, not in a shadow root: `a2ui.css` styles its parts. Not standard library only.
- `swim/quick.py`: the quick bar (`docs/COMMANDK.md`), Option+Space from anywhere (`desktop/quick.js`, a floating window
  showing `/quick`, `web/quick/`): a conversation with Zero's Main, a thread of Zero marked `quick`, shown in no list.
  Text first, ⌘N or Space in the empty box talks (voice.js); under the empty box, its last five conversations
  (`recent`; one archived by itself taken up again, `resume`). The window fits what it holds up to the screen's bottom, and
  the grip at its bottom resizes it (kept in the desktop app's `quick.json`). Closed, it is held five minutes, then archived in Zero (`sweep`); "Make it a thread"
  asks Zero's Main to start it in the workspace it is about, or keep it in Zero (`stay`). From it, Zero's Main may add a
  task or an event in any workspace (`may_write`, asked by server._compartment). Routes in `routes/quick.py`.
  Typed before a conversation starts, the bar also lists what matches across Swim (`find`: workspaces, threads, people,
  tasks, knowledge files, no model); Enter opens it in the main window, ⌘Enter asks Zero.
  Files go with a message as in the thread's composer: pasted, dropped (a folder too: each file in it, named by its path, `dropFiles` in `core.js`, shared with the composer), or picked with the + button
  (Shift or right click: a folder; ⌘U), uploaded to Zero at once (`attach` in `web/quick/quick.js`).
  Its keys are picked in Settings → General (`quick_keys`, `GET /api/ws/zero/quick/keys` for the desktop app, which
  holds them with `quick.use` and keeps the ones before when another app holds the new ones).
- `swim/consulted.py`: the sources a reply drew on, from the turn's tool calls (sub-agents' too) and their results
  (`agent._consulted`, kept on the run as `sources`), plus the pointers and web pages the reply names without reading them.
  Each is read (opened) or not (met in a search, or only named), in a category of `CATS`: Swim's own (knowledge,
  history, threads, backlog, mail, calls…), then outside (web, apps and databases, files). `web/consulted.js` draws one
  line per category under the reply, opened into its list; replies from before keep their History and Skills lines.
- `web/find.js`: Cmd+F (Ctrl+F), a find bar over the part of the screen the owner last clicked in (`SCOPES`: the conversation,
  the projector, the knowledge base's list or document, the file explorer or editor…; a new part joins with `data-find`). Matches
  are painted with the CSS Custom Highlight API, the DOM untouched, and found again when the page redraws; a text area is
  searched in its value. The projector's browser is searched by the desktop app (`findInPage`, `browser:find`); an HTML page
  projected, in its sandbox, by `web/framefind.js`, which the server adds to it (`projector.with_find`) and find.js asks by postMessage.
- `web/attachments.js`: a click on a document the owner brought into a thread opens it in a modal, a carousel of all the
  thread's when there are several, each drawn as the projector draws its kind (`SHOWS`).
- `web/archive.js`: every Archive button of a thread. When its branch holds work not merged, a modal asks: merge and
  archive, archive without merging, or delete (`DELETE /api/ws/<id>/threads/<tid>`, the owner only: `store.delete_thread`
  removes its worktree, branch, projections and file; the route its plan, terminals and agent's events, and unties the backlog).
- `swim/replan.py`: the plan checked at the end of a turn. When a reply sends no plan and steps are still to do, one step on
  Haiku, in the background, names the steps the reply shows are done, each with a quote Python finds in the reply (or a
  changed file's path). Forward only (todo or run to done; a blocked step is the owner's). Kept on the reply (`replan`), drawn
  under it by `web/replan.js` with an Undo on each (`POST …/threads/<tid>/replan/undo`).
- `swim/goallink.py`, `web/goallink.js`: goal links, which threads work toward the owner's list (today's goals and the week's,
  day.py), so a workspace's Home shows those and leaves side quests in Threads. A thread is on the list by a task of it
  (as `day.thread_ids`), by its own link (`goal` on the thread: a task or a goal of the week; written by Swim when titles.py
  names it, the same step asked, `offer`, `took`; or by the owner on the thread's page, `goal_by` "you", `{}` a side quest), or
  by its parent. The thread list says `goal` or `side` on each row (`_listed` in `routes/threads.py`); Home (`needsYou` in
  `web/inbox.js`) then shows the rows with a goal, whatever their state, and the mail of people who wait, never a side quest,
  even one that asks something. A day with no goals or freestyle has no list (`listed` is None): Home as before, what waits
  on the owner. `PUT …/threads/<tid>/goal` is the owner's only. No model of its own. Standard library only.
- `swim/titles.py`: a thread's title, named again by a step on Haiku after its 1st, 5th and 15th exchange (one agent reply each),
  in the background. A title the owner wrote (`named` on the thread) stays.
- `swim/skillfind.py`, `web/skills.js`: the skills catalogue, in the Agents page: a Library tab (the skills grouped by tag, filtered
  by words or a tag; a skill's tags are its header's `tags:`, the folder its repo keeps it in (`legal/skills/x` is `legal`) and the
  owner's, in `.tags.json`, `agents.set_tags`) and a Find tab that searches GitHub repos (`REPOS`, and the owner's in Zero's
  `skillrepos.json`) for any folder holding a SKILL.md, and installs one into the library. Standard library only.
- `swim/agents.py`: the specialists the owner hires beside Main. An agent is a folder that grows (brief,
  a cheatsheet it writes, notes on feedback), general in Zero's `.swim/agents/` or in one
  workspace's; the skills library; import from Claude Code, a file or a URL; what an agent changed in its
  folder and its skills each turn, and undo. Standard library only.
  Every skill lives in a library: an agent's own are the ids on the `skills:` line of its `agent.md` (`mine`), found in
  Zero's library for a general agent, its workspace's then Zero's for a workspace agent (`_lib_roots`), ticks aside. Its
  prompt shows them as a menu to pick from before any work (never pasted in full); they reach the plugin, `/id` and
  `used` with the library (`reach`). It improves one in place, in the library, which every agent using it shares: the
  skill's folder is one of its `_places`, so `learned`, `history` and `undo` follow it. Adding a skill to an agent puts it
  in the library and on its list; Remove takes it off the list only; `adopt` puts a library skill on it (copied into
  Zero's first for a general agent). A `skills/` folder an agent still holds (from before, a bundled or imported agent)
  is moved into its library once (`absorb`: the same skill kept once, another of that id named `<aid>-<id>`; `migrate`
  at start). The Library tab says which agents use each (`users`).
  A workspace gets the general agents and skills it ticks in its Preferences (`general`), and People once ticked (`people`):
  all off until ticked. Zero has them all. The Agents page lists Zero's agents not hired yet: Hire ticks one; Hire and adapt
  also opens a thread where it rewrites its brief for the project (`brief.md` in its folder there, read instead of its own).
  Specialists Swim ships with (`swim/bundled/agents/`: SDR, Demand Jenny, Asset producer, Accountant, Project manager, Warden) are made
  general agents of Zero once each at startup (`seed_agents`), ready to hire; one removed is not brought back.
  A specialist writes to people only back into a conversation its workspace's Inbox let in, by an email or message block
  with `reply:` that the owner sends: sending a mail or a message itself (an app, a connection, the shell) is refused in
  every mode (`gate.writes`, checked first by the hook, which a specialist's run keeps in Free too: `SWIM_SPECIALIST`);
  on a runner with no hook (Codex) its run gets no app nor connection (`NO_HOOKS` in agent.py). An event it books has no
  guest (`GUESTS_WHY`): what is urgent, it books as 30 minutes alone in the owner's calendar, its one way to reach them
  ("When something is urgent" in `agents.prompt`).
  Skills Swim brings itself (`builtin`) reach every run of every workspace, ticked nowhere: `a2ui` (surfaces.py) and each optional one the owner
  installed after Swim, `swim install <id>` (`EXTRAS`, `install_extra`: `avalanche`, the open-source workflow runtime's skill,
  fetched from its repo into `$SWIM_HOME/extras/`, kept in step daily; not shipped, so its name stays out of the public repo;
  `workflows` tells every agent to build a workflow with it, or, not installed, to offer the command). A library skill of the same id wins. And the project's own, kept in the standard place,
  `.agents/skills/` (Codex, Antigravity, VS Code, `npx skills`), from the run's folder up to its repo root (`project_skills`):
  Codex reads them itself, Claude Code gets them in the plugin, made apart for a folder that has some; they win over both.
  It stays one agent: skills, cheatsheet and habits (a general agent's are kept in Zero, `habits._zeros`) are shared.
  The library reaches each run as a Claude Code plugin, `swim` (`agents.plugin`, `--plugin-dir`, made in Zero's
  `runs/skills/<wid>/`): the owner calls a skill with `/<id>` in a message (`agents.called` adds the instruction to use it),
  completed as it is typed like the `!!` commands (`web/commands.js`).
  A skill a reply uses (the Skill tool, or a SKILL.md read: `agents.used`) shows while it runs, "Using the X skill", and
  under the reply, "Skills used" (`skills` on the message), a click reading its SKILL.md (`web/sources.js`).
- `swim/lessons.py`, `web/lessons.js`: lessons, a specialist's turn that changed how it works (its brief, cheatsheet, notes
  or a skill; its scratchpad and journal aside, `counts`). Its reply's `Learned:` line is taken out (`said`) and kept as the
  commit message (`agents.learned`, which returns the files and the commits) and as the lesson, in the workspace's
  `runs/lessons.json` with the commits, so Undo takes the whole turn back (`undo`, the owner's only). Shown under the reply
  (`lesson` on the message, `lessonLine`) and on the agent's page ("What it learned"); new until the owner opens that page
  (`seen`, a POST of the page's), counted per agent in /api/state (`lessons` on a workspace's entry) on the Agents tab of
  Preferences and each specialist's row (`lessonCount`). Main proposes a principle instead: a `principle` action
  (actions.py: the rule, `replace:` the line it changes, `source:` where the owner said it), added to doctrine.md on the owner's click.
- `swim/hire.py`: hiring a specialist. A first thread, "Set up <name>", on the model picked when hiring (then back to
  the workspace's): it reads its brief, sets its own series on the calendar (`agent` on the event, removed with it), proposes its
  habits, and the reply carries a setup card (`setup`). Also each specialist's `scratchpad.md` (its observations) and
  `journal.md` (one line a turn, written by Swim from the reply's `Did:` line), read on every turn.
- `swim/commands.py`: `!!` commands in a message (`!!later`, `!!fast`, `!!go` (aliases autopilot, yolo, epic: the turn it
  starts asks only what is critical, `gate.critical`: `SWIM_RISKY=go`, `bypassPermissions`, `go` on the thread for
  `permissions.owner_says`; the owner's alone, `commands.given`; a confirm card's Go ahead does the same), `!!plan`/`!!backlog`, `!!note`, `!!people`,
  `!!principles`, `!!agent`, `!!local` (alias mac): the thread's heavy work, evaluations, builds and test suites, runs on the workspace's build machine from then on, `local` on the thread until `!!server`, told each turn by `buildhost.prompt`; off with why where no build machine is set), one entry of `COMMANDS` each. Most add an instruction to what the agent reads; `!!fast`
  turns on Claude Code's fast mode for the turn; `!!later` holds the thread until the five-hour window is underpaced
  by half, checked every 30 minutes. The same check wakes a specialist whose `agent.md` header has an `idle:` line (its
  standing instruction, `commands.idle`, `wake_idle`): 2 h or less left of the five-hour window, at most a quarter of the share
  gone used, the week not ahead of pace; once per window, in the thread it was woken in last, else its newest top-level
  one, else a new one (`$SWIM_HOME/idle.json`). `web/commands.js` completes them as they are typed.
- `swim/voice.py`: voice, talking with a thread out loud (`docs/VOICE.md`). Gemini Live is the ears and the mouth: the page
  opens the session over a WebSocket (`web/voice.js`) with a short-lived token the server mints (standard library HTTPS,
  `GEMINI_API_KEY` from the keys), its setup locked; the thread's agent is the brain. To the owner it is one assistant: the voice answers
  where things stand itself, at once, from direct reads, and never says it asks the agent (`RULES`): real work goes to the
  agent by `ask_agent` silently, and its reply is said as the voice's own answer, no preamble about who did it (`ASK`
  tells the agent to write the answer first). The direct reads, all within `voice.reach` and clipped: `find_thread`
  (`find_threads`: titles and recent messages across the workspaces reached, the newest `DEEP` read whole), `read_thread`,
  `tasks` (a backlog, `TASKS_MAX`), `my_day` (day.py's day and week, only this workspace's goals outside Zero, `DAY_MAX`;
  also in the preload), `look_up` (kbsearch.py over the knowledge bases and the folders' Markdown, then the history),
  `read_source` (sources.py, `SOURCE_MAX`). The voice model's tools (`ask_agent`, a
  message marked `voice`; `follow_ups`; `look_up`; `calendar`, `calendar_edit`, `find_mail`, `read_mail`: the owner's calendars and mail read by the server at once, an edit done only on the owner's spoken word, `swim/voiceapps.py`; `briefing`, `find_thread`, `read_thread`, `tasks`, `my_day`, `read_source`, what goes on in every workspace from Zero, its own elsewhere, `voice.reach`, the briefing and the day also in its instructions; `read_page`, one public page fetched by the server, a public host only, each redirect checked; `show`; `answer_approval`), beside Gemini's own Google Search (`googleSearch` in the setup) for a quick fact go through `routes/voice.py`. It calls the agent by
  its name (`agent.who`), never Main. What comes back while the owner talks of something else (the agent's reply, a thread it
  started in another project, `voice.follow`) waits in the page's follow-up queue and is given at a lull (`voiceNext`); what was told is kept on the thread (`voice.told`), so
  a new session opens with what came back while the owner was away. In a voice thread (`voice`)
  each approval gets a fun word, and Swim checks the owner said it (`voice.heard`). `SwimVoice` is what the phone calls.
  The Talk button also shows where the chat starts a thread (`voiceCan`): it starts one with nothing in it (`voice` on
  the new thread's body, `store.create_thread(empty=True)`), the first words said name it; hung up before a word, it is deleted.
  A session's instructions and tools change by the kind of thread it talks in (`voice.SESSION`, `kind`: the text in
  `WORK`'s place, the thread's, tools dropped and added) and a hang-up may do more (`voice.CLOSE`); the page takes
  `call`, `onSaid` (each turn heard) and `onTool` (tools of its own) on `SwimVoice.start`.
- `swim/server.py`: the FastAPI app, its guard and the static files. Local only. An agent shows its badge
  (`permissions.badge`, the `X-Swim-Agent` header) and is let into its own workspace's routes only;
  Zero's agent may also read the others and start threads in them. A call with no badge is the owner's.
  A route that takes longer than `SLOW` (200 ms) leaves one line in the server's log, `Slow: GET /api/… took 512 ms`.
  `kill -USR1 <the server's pid>` writes what each of its threads is doing to the same log (`faulthandler`, not on Windows).
- `swim/routes/`: the JSON API, one module per part (`threads.py`, `knowledge.py`, `people.py`…), each with its
  `router`, listed in `routes/__init__.py`. `common.py` holds what several share. A new part gets its own module.
- `swim/web/`: the web app, plain HTML, CSS and JavaScript with no build step. One file per part, loaded in order by
  `index.html` into one shared scope: `core.js` (theme, helpers, the bar and the rail) first, `app.js` (the router) last,
  and between them `shortcuts.js`, `inbox.js`, `signin.js`, `approvals.js`, `thread.js`, `knowledge.js`, `admin.js`
  (the Agents page, and the helpers of Preferences), `prefs.js` (Preferences, in tabs: General, Agents, Access, Mail & calls,
  Habits, Guardian, Danger zone; the Access tab is `access.js`; Settings is Zero's Preferences, the global level the other workspaces take from, never the reverse),
  `dock.js` (the chat and terminals; what waits for the next message, its text and its documents, is a place's, kept per
  `draftKey` in this browser: `filesOf`, `keepFiles`). `people.js` is the People
  screen, `agents.js` the specialists' pages, `tasks.js` the Backlog panel: a workspace's backlog, shown where `panels` in
  its workspace.json holds `tasks`. The styles are split the same way, `base.css` first, then one `.css` per part. A new
  part gets its own files rather than growing a shared one: threads that touch the same file conflict at merge.
  What overlaps: an overlay (a modal, a take-over, the screensaver) is a `<dialog>` made by `overlay()` in `core.js`, opened in
  the browser's top layer (`showModal`; a popover with `{ modal: false }` when the page must stay usable): no z-index, the last
  one opened on top, and the projector's browser is put away while any is open (`COVERS`, by rule). The rest names one of the
  layers in `base.css` (`--z-page`, `--z-pop`, `--z-cover`, `--z-float`), never a number of its own.
- `swim/web/soup.js`: two easter eggs (VISION, "2% unhinged"): the screensaver, a Life soup after two idle minutes,
  and the Life board a double click on the wordmark opens.
- `swim/web/storybook.html`, `web/storybook/`: the storybook, every design choice on one page (`/storybook.html`, opened in the
  projector to annotate a piece): the palette worked out for any workspace colour, light and dark, the type, the layers, the Life
  icons, the controls, the conversation and every card, each drawn by the app's own code (its stylesheets read from index.html,
  its renderers loaded as the phone's page loads them; `api` replaced, so no button acts). Each story is a `[data-story]` that
  names the file drawing it. The cards are sample replies run through the real parsers by `scripts/storybook.py` into
  `storybook/samples.json` (run it again when a block changes; `tests/test_storybook.py` says when). A new card gets a story there.
  The screens outside a thread (the bar and rail, the Inbox, a mail, the calendar, Knowledge, Preferences, My day, the projector) are
  `storybook/pages.js`: each drawn by its own page function (`chrome`, `inbox`, `mail`, `calendar`, `knowledge`, `dayPage`…) into its
  story's box, given the id `main` while it draws (`sbPage`), the server's answers made up there (`SB_FIX`). A new screen gets an entry of `SCREENS`.
- `swim/web/devtools/`: tools for working on Swim, not part of the product. `palette.js`, the palette lab (Ctrl+Option+P):
  a floating panel: pick an origin colour, see its palette as a swatch and on the app, change any colour, read each
  in HSL, HSV, HWB and as the difference from the origin. Hooked
  by one `<script>` line in `index.html` and by wrapping `applyTheme`; delete both to remove it.
- `private/`: never published (`private/README.md`): the scaffolding Swim is developed and released with, and how we
  run it on a server (remote mode's docs and install scripts; its code stays in the product, inert until set up). The public
  Swim is local, on one computer: its README, CONCEPTS and SECURITY never send a reader into `private/`.
  `private/publish.py`: a release made public. This repository is private and keeps its history; the public one
  (`~/code/swim-public`, github.com/ereinach/swim) gets each release as one commit of the files alone, `private/` left out,
  and what is gated (below),
  after a check that no published Markdown links into it, a scan for the words in `~/.swim/publish-blocklist` (outside the
  repository: the list names what is private) and for secrets, then the tests. `--push` pushes it: the owner's Push of
  `main` from the branch menu sets off the habit that runs it (`branch.pushed`). Standard library only.
- Gated features (`private/gated.json`, `gate` in `private/publish.py`): a feature held back from the public Swim until it is
  good, while it runs here. Its entry names its own files (left out of a release) and the `words` nothing published may hold
  (a forgotten hook refuses the release, with its place); its lines in shared files carry a mark in a comment (the word gated,
  a colon, its name: that line is left out; with `-begin` and `-end`, the lines between). So a gated feature hooks in by
  lines that can go: an import and `ROUTERS.append` of its own at the end of `routes/__init__.py`, `agent.MORE` for a prompt
  section, `typeof fn === 'function'` in the page. `python3 private/publish.py --gated` lists them, `--release <name>` takes
  the marks and the entry off, to commit. A new feature not ready for everyone starts gated; `private/README.md` says how.
- `scripts/screenshots.py`, `scripts/demo/world.py`: the README's screenshots, taken on a made-up world (four projects, people, threads, mail) in a throwaway home with no agent and no account, light and dark; refused when a page holds a word of the publish blocklist. Keep the world up to date as Swim grows.
- `tests/`: run with `uv run pytest`. The desktop app's tests are Node's (`tests/desktop/*.test.js`, `node --test`), run by
  `tests/test_desktop.py` when Node is there; their fixtures are in `tests/fixtures/`.

## Rules

- Keep it simple. No new dependency, framework or build step without the owner asking.
  The one build step is `web-build/` (esbuild), run only to upgrade what `web/vendor/` takes from npm; its output is committed.
- The app is Swim. Never write its old name, but in `swim/legacy.py`. A branch started before the rename (it still has
  `swarmy/server.py`): run `python3 scripts/rename-to-swim.py` on it and commit, then merge the folder's branch into it <!-- legacy-name -->
  (or its parent's): the lines that only changed name now agree on both sides. Test, then merge as usual.
- Swim never writes outside `.swim/` in a workspace folder on its own. One exception: in a
  folder that is a git repo, it creates one branch per thread, `swim/<thread id>`. The owner may
  edit the folder's existing `.md` files from Knowledge; that write is theirs, and is not committed.
- A thread's agent works in its own worktree, `.swim/worktrees/<thread id>/`, never in the folder
  itself. The folder changes only when the thread is merged: by the owner's Merge button, or by its agent without
  asking once the work is done (gate.py lets the call through; the route lets an agent merge only its own thread or a
  sub-thread of its own). Merges into one branch take turns (`store._turn`), and one into a parent thread whose agent is
  mid-turn is held (`merge_held`) and made when that turn ends (`agent.merge_held`). A merge that conflicts changes nothing;
  into the folder, fixing it waits on the owner's confirm; into a parent thread, the agents resolve it themselves. An archived thread's worktree and branch may be gone:
  ask `store.thread_dir` for the place, never build the path.
- Run the tests before saying a change works.

## When you are Main working on Swim from inside Swim

- The app you are running in is the code in the workspace folder, not your worktree. Your changes
  show only after your thread is merged: web changes on page reload after the merge.
- Backend changes load only after the merge and a restart: ask the owner to click "Restart Swim" in Settings,
  or run `curl -X POST -H 'X-Swim: 1' "$SWIM_URL/api/restart"`. Your own run survives it.
- Changes to the desktop window (`desktop/`) load only after the merge and once the owner quits Swim (menu bar icon, Quit
  Swim) and opens it again: "Restart Swim" restarts the server, not the window. Say so in your reply. Only the readers
  (`desktop/readers/`) are loaded again by themselves, at the next read. Settings says when the window runs old code.
- Do not start a second server on the same port, and do not kill the running one.
- Swim commits your work to the thread's branch. Never push without being asked.
